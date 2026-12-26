import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { fetchJob, pauseJob, resumeJob, scheduleJob, type Job } from "@/api/jobs";
import { POLL_MS } from "@/composables/useJob";
import { i18n } from "@/i18n";

import JobProgress from "./JobProgress.vue";

vi.mock("@/api/jobs", async (original) => ({
    ...(await original<typeof import("@/api/jobs")>()),
    fetchJob: vi.fn(),
    pauseJob: vi.fn(),
    resumeJob: vi.fn(),
    scheduleJob: vi.fn(),
}));

const askSchedule = vi.fn();
vi.mock("@/composables/useSchedule", () => ({ useSchedule: () => askSchedule }));

function job(changes: Partial<Job> = {}): Job {
    return {
        id: 4,
        type: "demo",
        exam_id: null,
        status: "running",
        done: 12,
        total: 30,
        start_at: null,
        end_at: null,
        pause_reason: null,
        resume_after: null,
        error: null,
        created_at: "2027-01-12T10:00:00Z",
        updated_at: "2027-01-12T10:00:12Z",
        finished_at: null,
        ...changes,
    };
}

let wrapper: VueWrapper | undefined;
let finished: Job[] = [];

function mountProgress(schedulable = false): VueWrapper {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(JobProgress, {
                        jobId: 4,
                        title: "Rendering pages",
                        schedulable,
                        onFinished: (ended: Job) => finished.push(ended),
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return wrapper;
}

beforeEach(() => {
    vi.useFakeTimers();
    finished = [];
});

afterEach(() => {
    wrapper?.unmount();
    vi.useRealTimers();
    vi.clearAllMocks();
    document.body.innerHTML = "";
});

describe("JobProgress", () => {
    it("shows the progress and follows the job every second until it's done", async () => {
        vi.mocked(fetchJob)
            .mockResolvedValueOnce(job())
            .mockResolvedValueOnce(job({ done: 29 }))
            .mockResolvedValue(job({ status: "done", done: 30 }));
        const card = mountProgress();
        await flushPromises();
        expect(card.text()).toContain("Running");
        expect(card.text()).toContain("12 / 30");
        expect(card.text()).toContain("40 %");

        await vi.advanceTimersByTimeAsync(POLL_MS);
        expect(card.text()).toContain("29 / 30");
        await vi.advanceTimersByTimeAsync(POLL_MS);
        expect(card.text()).toContain("Done");
        expect(finished).toHaveLength(1);

        await vi.advanceTimersByTimeAsync(POLL_MS * 5);
        expect(fetchJob).toHaveBeenCalledTimes(3); // no more polling once it's done
    });

    it("pauses and resumes, showing the new state at once", async () => {
        vi.mocked(fetchJob)
            .mockResolvedValueOnce(job())
            .mockResolvedValue(job({ status: "pausing" })); // what the backend says after it
        vi.mocked(pauseJob).mockResolvedValue(job({ status: "pausing" }));
        vi.mocked(resumeJob).mockResolvedValue(job({ status: "queued" }));
        const card = mountProgress();
        await flushPromises();

        await card.get("button").trigger("click"); // Pause
        await flushPromises();
        expect(pauseJob).toHaveBeenCalledWith(4);
        expect(card.text()).toContain("Pausing: the running step finishes first");

        vi.mocked(fetchJob).mockResolvedValue(job({ status: "paused", pause_reason: "manual" }));
        await vi.advanceTimersByTimeAsync(POLL_MS);
        expect(card.text()).toContain("Paused");
        const resume = card.findAll("button").find((b) => b.text() === "Resume");
        await resume?.trigger("click");
        await flushPromises();
        expect(resumeJob).toHaveBeenCalledWith(4);
        expect(finished).toHaveLength(0);
    });

    it("keeps one round of polling when Pause is clicked while a request is on its way", async () => {
        vi.mocked(fetchJob).mockResolvedValueOnce(job());
        vi.mocked(pauseJob).mockResolvedValue(job({ status: "pausing" }));
        const card = mountProgress();
        await flushPromises();

        // The next request is slow: its answer (still running) comes after the pause.
        let answer: ((value: Job) => void) | undefined;
        vi.mocked(fetchJob).mockImplementationOnce(
            () => new Promise<Job>((resolve) => (answer = resolve)),
        );
        await vi.advanceTimersByTimeAsync(POLL_MS);
        vi.mocked(fetchJob).mockResolvedValue(job({ status: "pausing" }));
        await card.get("button").trigger("click"); // Pause
        await flushPromises();
        answer?.(job());
        await flushPromises();
        expect(card.text()).toContain("Pausing"); // the outdated answer isn't shown

        const before: number = vi.mocked(fetchJob).mock.calls.length;
        await vi.advanceTimersByTimeAsync(POLL_MS * 3);
        expect(vi.mocked(fetchJob).mock.calls.length - before).toBe(3); // once a second
    });

    it("says why it paused and when it continues", async () => {
        vi.mocked(fetchJob).mockResolvedValue(
            job({
                status: "paused",
                pause_reason: "usage_limit",
                resume_after: "2027-01-12T13:30:00Z",
            }),
        );
        const card = mountProgress();
        await flushPromises();

        expect(card.text()).toContain("Paused: usage limit reached; continues at");
        expect(card.findAll("button").map((b) => b.text())).toEqual(["Resume", "Cancel"]);
    });

    it("reminds to keep the laptop awake while a job waits for its start", async () => {
        vi.mocked(fetchJob).mockResolvedValue(
            job({ status: "scheduled", done: 0, total: null, start_at: "2027-01-13T01:00:00Z" }),
        );
        const card = mountProgress();
        await flushPromises();

        expect(card.text()).toContain("Starts at");
        expect(card.text()).toContain("Keep the laptop plugged in and awake");
        // An empty bar, not a busy one: nothing happens yet.
        expect(card.get("[role=progressbar]").attributes("data-state")).not.toBe("indeterminate");
    });

    it("starts a waiting run now or gives it a new time", async () => {
        const waiting: Job = job({
            status: "scheduled",
            done: 0,
            total: null,
            start_at: "2027-01-13T01:00:00Z",
            end_at: "2027-01-13T05:00:00Z",
        });
        vi.mocked(fetchJob).mockResolvedValue(waiting);
        vi.mocked(scheduleJob).mockResolvedValue(job({ status: "queued" }));
        const card = mountProgress(true);
        await flushPromises();

        await card.get("[data-start-now]").trigger("click");
        await flushPromises();
        expect(scheduleJob).toHaveBeenCalledWith(4, null, null);

        vi.mocked(fetchJob).mockResolvedValue(waiting);
        await vi.advanceTimersByTimeAsync(POLL_MS);
        askSchedule.mockResolvedValue({ start_at: "2027-01-14T01:00:00Z", end_at: null });
        await card.get("[data-change-time]").trigger("click");
        await flushPromises();
        expect(askSchedule.mock.calls[0]?.[0].current).toEqual(waiting); // starts from its times
        expect(scheduleJob).toHaveBeenLastCalledWith(4, "2027-01-14T01:00:00Z", null);
    });

    it("schedules a paused run again, e.g. the next night", async () => {
        vi.mocked(fetchJob).mockResolvedValue(
            job({ status: "paused", pause_reason: "end_time", end_at: null }),
        );
        const card = mountProgress(true);
        await flushPromises();
        expect(card.findAll("button").map((b) => b.text())).toEqual([
            "Resume",
            "Schedule…",
            "Cancel",
        ]);

        askSchedule.mockResolvedValue(undefined); // closed without choosing
        await card.get("[data-schedule-again]").trigger("click");
        await flushPromises();
        expect(scheduleJob).not.toHaveBeenCalled();
        expect(askSchedule.mock.calls[0]?.[0].current).toBeUndefined(); // the last used times
    });
});
