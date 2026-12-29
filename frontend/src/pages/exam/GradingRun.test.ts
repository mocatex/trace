import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchAi } from "@/api/ai";
import type { Exam } from "@/api/exams";
import { fetchGrading, startGrading, type Grading } from "@/api/grading";
import { fetchJob, type Job } from "@/api/jobs";
import { claudeCodeAi, fakeAi } from "@/components/ai/testing";
import JobProgress from "@/components/JobProgress.vue";
import { i18n } from "@/i18n";

import GradingRun from "./GradingRun.vue";

vi.mock("@/api/grading", () => ({ fetchGrading: vi.fn(), startGrading: vi.fn() }));
const askSchedule = vi.fn();
vi.mock("@/composables/useSchedule", () => ({ useSchedule: () => askSchedule }));
vi.mock("@/api/ai", () => ({ fetchAi: vi.fn() }));
vi.mock("@/api/jobs", async (original) => ({
    ...(await original<typeof import("@/api/jobs")>()),
    fetchJob: vi.fn(),
}));

function exam(status: string): Exam {
    return {
        id: 5,
        status,
        archived_at: null,
        course: {
            id: 1,
            term: "2026/27",
            school_class: { id: 1, name: "INF23a", archived_at: null },
            module: { id: 1, code: "m319", name: null, archived_at: null },
        },
    } as unknown as Exam;
}

function job(status: Job["status"], done = 0): Job {
    return {
        id: 9,
        type: "grade",
        exam_id: 5,
        status,
        done,
        total: 6,
        start_at: null,
        end_at: null,
        pause_reason: null,
        resume_after: null,
        error: null,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:00:00Z",
        finished_at: null,
    };
}

function grading(counts: Partial<Grading>): Grading {
    return {
        answers: 6,
        graded: 0,
        blank: 0,
        by_hand: 0,
        flagged: 0,
        stale: 0,
        open: 0,
        calibration: { on: false, needed: 0, ready: 0 },
        cohort: { on: true, to_do: 0, waiting: 0, done: 0, failed: 0, too_few: 0 },
        run: null,
        ...counts,
    };
}

function router() {
    return createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:all(.*)*", component: { render: () => null } }],
    });
}

let wrapper: VueWrapper | undefined;

async function mountRun(status = "grading", onChanged = vi.fn()): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(GradingRun, { exam: exam(status), onChanged })),
        ),
        { global: { plugins: [i18n, ui, router()] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function startButton(): HTMLButtonElement | null {
    return document.querySelector<HTMLButtonElement>("[data-start-grading]");
}

function laterButton(): HTMLButtonElement | null {
    return document.querySelector<HTMLButtonElement>("[data-schedule-grading]");
}

/** The line with the results, e.g. "4 answers graded · 2 with a flag". */
function summary(): string | undefined {
    return document
        .querySelector("[data-summary]")
        ?.textContent.replaceAll(/\s+/g, " ")
        .replaceAll(/ ?· ?/g, " · ")
        .trim();
}

function usage(): string | undefined {
    return document.querySelector("[data-run-usage] [data-usage-bar]")?.textContent;
}

describe("GradingRun", () => {
    beforeEach(() => {
        vi.mocked(fetchJob).mockResolvedValue(job("queued"));
        vi.mocked(fetchAi).mockResolvedValue(fakeAi());
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("offers to grade the answers without a result, and starts a run", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6 }));
        vi.mocked(startGrading).mockResolvedValue(grading({ open: 6, run: job("queued") }));
        const run = await mountRun();
        expect(startButton()?.textContent.trim()).toBe("Grade 6 answers");

        startButton()?.click();
        await flushPromises();
        expect(startGrading).toHaveBeenCalledWith(5, undefined);
        expect(startButton()).toBeNull(); // a run is on its way
        expect(run.findComponent(JobProgress as Component).exists()).toBe(true);
    });

    it("waits for the calibration examples before a run can start", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ open: 6, calibration: { on: true, needed: 2, ready: 1 } }),
        );
        await mountRun();
        expect(startButton()).toBeNull();
        expect(document.querySelector("[data-calibration-missing]")?.textContent).toContain(
            "1 of 2 exercises ready",
        );
    });

    it("offers the cohort pass when only it is left, and says how far it is", async () => {
        const cohort = { on: true, to_do: 2, waiting: 0, done: 3, failed: 1, too_few: 1 };
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 30, cohort, run: job("cancelled") }),
        );
        await mountRun();
        expect(startButton()?.textContent.trim()).toBe("Compare 2 exercises");
        expect(summary()).toBe(
            "30 answers graded · 3 of 6 exercises compared · 1 without a usable comparison · " +
                "1 exercise with too few answers to compare",
        );
    });

    it("before the first grade: one line that says how many are ready", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6 }));
        const run = await mountRun();
        expect(document.querySelector("[data-ready-to-grade]")?.textContent.trim()).toBe(
            "6 answers ready to grade",
        );
        expect(summary()).toBeUndefined();
        expect(run.findComponent(GradingRun as Component).emitted("untouched")).toEqual([[true]]);
    });

    it("shows how full the 5-hour window is while Claude Code grades", async () => {
        vi.mocked(fetchAi).mockResolvedValue(claudeCodeAi());
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("running") }));
        await mountRun();
        expect(usage()).toContain("37 % used");
    });

    it("shows no usage window with the fake grader or without a run", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("running") }));
        await mountRun();
        expect(usage()).toBeUndefined();
        expect(fetchAi).toHaveBeenCalled();
        wrapper?.unmount();

        vi.mocked(fetchAi).mockClear().mockResolvedValue(claudeCodeAi());
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6 }));
        await mountRun();
        expect(usage()).toBeUndefined();
        expect(fetchAi).not.toHaveBeenCalled();
    });

    it("starts a run at a set time", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6 }));
        vi.mocked(startGrading).mockResolvedValue(grading({ open: 6, run: job("scheduled") }));
        const night = { start_at: "2026-12-28T01:00:00Z", end_at: "2026-12-28T05:00:00Z" };
        askSchedule.mockResolvedValueOnce(undefined).mockResolvedValueOnce(night);
        await mountRun();

        laterButton()?.click(); // closed without choosing: nothing starts
        await flushPromises();
        expect(startGrading).not.toHaveBeenCalled();
        laterButton()?.click();
        await flushPromises();
        expect(startGrading).toHaveBeenCalledWith(5, night);
        expect(laterButton()).toBeNull();
    });

    it("tells a finished run in one line, and that the review comes next", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 4, flagged: 2, blank: 1, by_hand: 1, run: job("done", 6) }),
        );
        const run = await mountRun("review");
        expect(summary()).toBe("4 answers graded · 2 with a flag · 1 to grade by hand · 1 blank");
        expect(document.querySelector("[data-nothing-to-do]")).not.toBeNull();
        expect(document.querySelector("[data-to-review]")).not.toBeNull();
        expect(document.querySelector("[data-complete]")).not.toBeNull();
        expect(startButton()).toBeNull();
        expect(run.findComponent(JobProgress as Component).exists()).toBe(false);
    });

    it("says while the AI grades that nothing is to do", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 1, open: 5, run: job("running", 1) }),
        );
        await mountRun();
        expect(document.querySelector("[data-nothing-to-do]")).not.toBeNull();
        expect(document.querySelector("[data-to-review]")).toBeNull();
    });

    it("offers in the review to redo what went out of date there", async () => {
        const cohort = { on: true, to_do: 1, waiting: 0, done: 2, failed: 0, too_few: 0 };
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 30, cohort, run: job("done", 6) }),
        );
        await mountRun("review");
        expect(startButton()?.textContent.trim()).toBe("Compare 1 exercise again");
        expect(document.querySelector("[data-complete]")).toBeNull();
        wrapper?.unmount();

        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 30, stale: 2, run: job("done", 6) }),
        );
        await mountRun("review");
        expect(startButton()?.textContent.trim()).toBe("Grade 2 answers");
    });

    it("keeps the run's card while it failed or is paused", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("failed") }));
        const run = await mountRun();
        expect(run.findComponent(JobProgress as Component).exists()).toBe(true);
    });

    it("offers the rest after a run, e.g. stale grades after a new rubric", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 3, stale: 3, run: job("done", 6) }),
        );
        await mountRun();
        expect(startButton()?.textContent.trim()).toBe("Grade 3 more answers");
    });

    it("reloads the counts and the exam once the run ends", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("running") }));
        const changed = vi.fn();
        const run = await mountRun("grading", changed);
        vi.mocked(fetchGrading).mockResolvedValue(grading({ graded: 6, run: job("done", 6) }));

        run.findComponent(JobProgress as Component).vm.$emit("finished", job("done", 6));
        await flushPromises();
        expect(changed).toHaveBeenCalledOnce();
        expect(summary()).toContain("6 answers graded");
    });
});
