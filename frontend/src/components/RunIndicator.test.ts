import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchRecentRuns, type RecentRun } from "@/api/grading";
import type { Job, JobStatus } from "@/api/jobs";
import { BUSY_MS, IDLE_MS, useGradingRuns, type GradingRuns } from "@/composables/useGradingRuns";
import { i18n } from "@/i18n";

import RunIndicator from "./RunIndicator.vue";

vi.mock("@/api/grading");

function run(id: number, status: JobStatus, changes: Partial<Job> = {}): RecentRun {
    return {
        job: {
            id,
            type: "grade",
            exam_id: 3,
            status,
            done: 12,
            total: 33,
            start_at: null,
            end_at: null,
            pause_reason: null,
            resume_after: null,
            error: null,
            created_at: "2026-12-27T10:00:00Z",
            updated_at: "2026-12-27T10:00:00Z",
            finished_at: null,
            ...changes,
        },
        exam: { id: 3, code: "M319-INF23A-01", title: "Test 1: Grundlagen" },
    };
}

/** Today at this local time, as the backend sends it. */
function today(hours: number, minutes: number): string {
    const at = new Date();
    at.setHours(hours, minutes, 0, 0);
    return at.toISOString();
}

let wrapper: VueWrapper | undefined;
/** What the Grading step uses. */
let handle: GradingRuns | undefined;

const GradingStepStandIn = defineComponent(() => {
    handle = useGradingRuns();
    return () => null;
});

async function mountIndicator(...answers: RecentRun[][]): Promise<void> {
    for (const answer of answers) {
        vi.mocked(fetchRecentRuns).mockResolvedValueOnce(answer);
    }
    vi.mocked(fetchRecentRuns).mockResolvedValue(answers.at(-1) ?? []);
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => [h(RunIndicator), h(GradingStepStandIn)])),
        {
            global: {
                plugins: [
                    i18n,
                    ui,
                    createRouter({
                        history: createMemoryHistory(),
                        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
                    }),
                ],
            },
            attachTo: document.body,
        },
    );
    await flushPromises();
}

function cards(): HTMLElement[] {
    return [...document.querySelectorAll<HTMLElement>("[data-run]")];
}

function text(card: HTMLElement | undefined, selector: string): string | undefined {
    return card?.querySelector(selector)?.textContent.trim();
}

async function next(ms: number = BUSY_MS): Promise<void> {
    await vi.advanceTimersByTimeAsync(ms);
    await flushPromises();
}

describe("RunIndicator", () => {
    beforeEach(() => {
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    });

    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        localStorage.clear();
        vi.useRealTimers();
        vi.clearAllMocks();
    });

    it("shows a running run with its exam, state and count, and its progress in the tab", async () => {
        await mountIndicator([run(9, "running")]);
        const [card] = cards();
        expect(card?.textContent).toContain("M319-INF23A-01");
        expect(card?.textContent).toContain("Test 1: Grundlagen");
        expect(text(card, "[data-run-state]")).toBe("Running");
        expect(text(card, "[data-run-count]")).toBe("12 / 33");
        expect(card?.querySelector("a")?.getAttribute("href")).toBe("/exams/3/grading");
        expect(card?.querySelector("[data-dismiss]")).toBeNull();
        expect(document.title).toBe("36 % · TRACE");
    });

    it("keeps a run that has ended until it's put away", async () => {
        await mountIndicator([run(9, "running")], [run(9, "done", { done: 33 })]);
        await next();
        expect(cards()[0]?.dataset.status).toBe("done");
        expect(document.title).toBe("✓ Done · TRACE");

        cards()[0]?.querySelector<HTMLButtonElement>("[data-dismiss]")?.click();
        await flushPromises();
        expect(cards()).toEqual([]);
        expect(document.title).toBe("TRACE");
        expect(JSON.parse(localStorage.getItem("trace-seen-runs") ?? "")).toEqual([9]);
    });

    it("lets a run that has ended go once its exam's Grading step is open", async () => {
        await mountIndicator([run(9, "running")], [run(9, "failed")]);
        await next();
        expect(document.title).toBe("Failed · TRACE");
        handle?.seeExam(3);
        await flushPromises();
        expect(cards()).toEqual([]);
    });

    it("doesn't bring up runs that had ended before this browser first looked", async () => {
        await mountIndicator([run(9, "running"), run(8, "done"), run(7, "failed")]);
        expect(cards().map((card) => card.dataset.run)).toEqual(["9"]);
        expect(JSON.parse(localStorage.getItem("trace-seen-runs") ?? "")).toEqual([8, 7]);
    });

    it("says why a run waits, also in the tab", async () => {
        await mountIndicator([
            run(9, "paused", { pause_reason: "usage_limit", resume_after: today(23, 30) }),
        ]);
        expect(text(cards()[0], "[data-run-state]")).toBe("Paused until 23:30");
        expect(document.title).toBe("Paused · TRACE");

        wrapper?.unmount();
        await mountIndicator([run(10, "scheduled", { start_at: today(23, 45), total: null })]);
        expect(text(cards()[0], "[data-run-state]")).toBe("Starts at 23:45");
        expect(document.title).toBe("Starts 23:45 · TRACE");
    });

    it("asks every 2 s while a run is unfinished and every 10 s otherwise", async () => {
        await mountIndicator([], [], [run(9, "queued", { total: null })]);
        expect(fetchRecentRuns).toHaveBeenCalledTimes(1);
        await next(BUSY_MS);
        expect(fetchRecentRuns).toHaveBeenCalledTimes(1); // nothing unfinished: waits 10 s
        await next(IDLE_MS - BUSY_MS);
        expect(fetchRecentRuns).toHaveBeenCalledTimes(2);
        handle?.refresh(); // e.g. a run was just started
        await flushPromises();
        expect(fetchRecentRuns).toHaveBeenCalledTimes(3);
        expect(document.title).toBe("Grading · TRACE");
        await next(BUSY_MS);
        expect(fetchRecentRuns).toHaveBeenCalledTimes(4);
    });
});
