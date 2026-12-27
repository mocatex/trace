import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";

import type { Exam } from "@/api/exams";
import { fetchGrading, startGrading, type Grading } from "@/api/grading";
import { fetchJob, type Job } from "@/api/jobs";
import { fetchClaudeCode, type ClaudeCode } from "@/api/settings";
import JobProgress from "@/components/JobProgress.vue";
import { i18n } from "@/i18n";

import GradingRun from "./GradingRun.vue";

vi.mock("@/api/grading", () => ({ fetchGrading: vi.fn(), startGrading: vi.fn() }));
const askSchedule = vi.fn();
vi.mock("@/composables/useSchedule", () => ({ useSchedule: () => askSchedule }));
vi.mock("@/api/settings", () => ({ fetchClaudeCode: vi.fn() }));
vi.mock("@/api/jobs", async (original) => ({
    ...(await original<typeof import("@/api/jobs")>()),
    fetchJob: vi.fn(),
}));

function exam(status: string): Exam {
    return {
        id: 5,
        status,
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
        run: null,
        ...counts,
    };
}

let wrapper: VueWrapper | undefined;

async function mountRun(status = "grading", onChanged = vi.fn()): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(GradingRun, { exam: exam(status), onChanged })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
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

function tile(key: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(`[data-tile="${key}"]`);
}

function claudeCode(inUse: boolean): ClaudeCode {
    return {
        in_container: true,
        in_use: inUse,
        version: "2.1.346",
        expected_version: "2.1.346",
        logged_in: true,
        auth_method: "oauth_token",
        grading: { model: "claude-opus-5-6", effort: "high" },
        preparing: null,
        models_from: "account",
        report: {
            checked_at: "2026-12-27T10:00:00Z",
            five_hour: { used: 0.62, resets_at: null },
            using_extra_usage: false,
        },
        issue: null,
    };
}

function usage(): string | undefined {
    return document.querySelector("[data-run-usage] [data-usage-bar]")?.textContent;
}

describe("GradingRun", () => {
    beforeEach(() => {
        vi.mocked(fetchJob).mockResolvedValue(job("queued"));
        vi.mocked(fetchClaudeCode).mockResolvedValue(claudeCode(false));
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

    it("shows how full the 5-hour window is while Claude Code grades", async () => {
        vi.mocked(fetchClaudeCode).mockResolvedValue(claudeCode(true));
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("running") }));
        await mountRun();
        expect(usage()).toContain("62 % used");
    });

    it("shows no usage window with the fake grader or without a run", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6, run: job("running") }));
        await mountRun();
        expect(usage()).toBeUndefined();
        expect(fetchClaudeCode).toHaveBeenCalled();
        wrapper?.unmount();

        vi.mocked(fetchClaudeCode).mockClear().mockResolvedValue(claudeCode(true));
        vi.mocked(fetchGrading).mockResolvedValue(grading({ open: 6 }));
        await mountRun();
        expect(usage()).toBeUndefined();
        expect(fetchClaudeCode).not.toHaveBeenCalled();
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

    it("counts the results, and points out flags and answers to grade by hand", async () => {
        vi.mocked(fetchGrading).mockResolvedValue(
            grading({ graded: 4, flagged: 2, blank: 1, by_hand: 1, run: job("done", 6) }),
        );
        await mountRun("review");
        expect(tile("graded")?.textContent).toContain("4");
        expect(tile("flagged")?.className).toContain("border-warning");
        expect(tile("byHand")?.className).toContain("border-warning");
        expect(tile("stale")?.className).not.toContain("border-warning");
        expect(startButton()).toBeNull();
        expect(document.querySelector("[data-graded]")).not.toBeNull();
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
        expect(tile("graded")?.textContent).toContain("6");
    });
});
