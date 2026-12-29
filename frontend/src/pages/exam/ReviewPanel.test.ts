import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchAnswerDetail, type AnswerResult, type ExerciseAnswers } from "@/api/grading";
import {
    approveGrades,
    fetchReview,
    seeObservation,
    takeBackApprovals,
    type Review,
    type ReviewItem,
} from "@/api/review";
import { i18n } from "@/i18n";

import ReviewPanel from "./ReviewPanel.vue";

vi.mock("@/api/grading");
vi.mock("@/api/review");
vi.mock("@/api/exercises");

const EXAM = {
    id: 3,
    status: "review",
    forms: [{ id: 1, kind: "class", label: null, exercises: [{ id: 5 }] }],
} as unknown as Exam;

function answer(sheet: number, changes: Partial<AnswerResult> = {}): AnswerResult {
    return {
        sheet_id: sheet,
        copy_id: sheet,
        copy_number: sheet,
        pseudonym: `P${String(sheet)}`,
        student: null,
        state: "graded",
        points: 3,
        flags: [],
        warnings: [],
        parts: [],
        own: false,
        example: false,
        ...changes,
    };
}

function observation(seenAt: string | null): ExerciseAnswers["observations"][number] {
    return {
        id: 40,
        type: "misconception",
        description: "Many start at 1",
        pseudonyms: [],
        acknowledged_at: seenAt,
    };
}

function review(
    states: Record<number, ReviewItem["state"]> = {},
    changes: Partial<ExerciseAnswers> = {},
): Review {
    return {
        items: [1, 2, 7, 8].map((id) => ({
            sheet_id: id,
            copy_id: id,
            exercise_id: 5,
            grade_id: id + 100,
            outcome: id > 6 ? "blank" : "graded",
            reason: "flag",
            state: states[id] ?? "open",
        })),
        exercises: [
            {
                exercise_id: 5,
                label: "1",
                title: "Loops",
                max_points: 4,
                answers: [
                    answer(1),
                    answer(2),
                    answer(7, { state: "blank", points: 0 }),
                    answer(8, { state: "blank", points: 0 }),
                ],
                cohort: "done",
                observations: [observation(null)],
                ...changes,
            },
        ],
    };
}

let wrapper: VueWrapper | undefined;

async function mountPanel(found: Review): Promise<void> {
    vi.mocked(fetchReview).mockResolvedValue(found);
    vi.mocked(fetchAnswerDetail).mockReturnValue(new Promise(() => undefined));
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:all(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ReviewPanel, { exam: EXAM }))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

async function press(key: string): Promise<void> {
    (document.activeElement ?? document.body).dispatchEvent(
        new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

describe("ReviewPanel", () => {
    beforeEach(() => {
        localStorage.clear();
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("leads through the observations, the answers and the blank ones", async () => {
        const seen = { observations: [observation("2026-12-29T10:00:00Z")] };
        await mountPanel(review({ 1: "approved" }));
        expect(find("[data-review-progress]")?.textContent).toContain("1 of 4");
        expect(find("[data-continue]")?.textContent).toContain("3 left");

        find("[data-continue]")?.click();
        await flushPromises();
        expect(find("[data-review-observations]")).not.toBeNull();

        vi.mocked(seeObservation).mockResolvedValue(review({ 1: "approved" }, seen));
        await press("Enter");
        expect(seeObservation).toHaveBeenCalledWith(3, 40, true);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(2); // 1 is approved already

        await press("ArrowRight");
        expect(find("[data-review-blank]")).not.toBeNull();
        vi.mocked(approveGrades).mockResolvedValue(
            review({ 1: "approved", 7: "approved", 8: "approved" }, seen),
        );
        await press("Enter");
        expect(approveGrades).toHaveBeenCalledWith(3, [107, 108]);
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(2); // the only one left

        vi.mocked(takeBackApprovals).mockResolvedValue(review({ 1: "approved" }, seen));
        await press("z");
        expect(takeBackApprovals).toHaveBeenCalledWith(3, [107, 108]);
        expect(find("[data-review-blank]")).not.toBeNull();
    });

    it("comes back to the blank answers from one opened there", async () => {
        await mountPanel(review({ 1: "approved", 2: "approved" }, { observations: [] }));
        find("[data-continue]")?.click();
        await flushPromises();
        find("[data-review-blank] [data-thumb='8']")?.click();
        await flushPromises();
        expect(fetchAnswerDetail).toHaveBeenLastCalledWith(8);

        find("[data-back]")?.click();
        await flushPromises();
        expect(find("[data-review-blank]")).not.toBeNull();
        expect(find("[data-back]")).toBeNull();
    });

    it("confirms the open blank answers together", async () => {
        vi.mocked(approveGrades).mockResolvedValue(review({ 7: "approved", 8: "approved" }));
        await mountPanel(review({ 7: "approved" }));
        expect(document.querySelectorAll("[data-thumb]")).toHaveLength(1);

        find("[data-confirm-blank]")?.click();
        await flushPromises();

        expect(approveGrades).toHaveBeenCalledWith(3, [108]);
        expect(find("[data-confirm-blank]")).toBeNull();
        expect(find("[data-undo-blank]")).not.toBeNull();
    });

    it("ticks an observation off as seen", async () => {
        vi.mocked(seeObservation).mockResolvedValue(
            review({}, { observations: [observation("2026-12-29T10:00:00Z")] }),
        );
        await mountPanel(review());

        find("[data-seen]")?.click();
        await flushPromises();

        expect(seeObservation).toHaveBeenCalledWith(3, 40, true);
        expect(find("[data-seen]")?.getAttribute("aria-pressed")).toBe("true");
    });

    it("says when everything is checked", async () => {
        await mountPanel(
            review(
                { 1: "approved", 2: "overridden", 7: "approved", 8: "approved" },
                { observations: [] },
            ),
        );

        expect(find("[data-review-progress]")?.textContent).toContain("Everything is checked");
        expect(find("[data-continue]")).toBeNull();
    });

    it("points to the grading when a comparison is out of date", async () => {
        await mountPanel(review({}, { cohort: "to_do" }));

        expect(find("[data-out-of-date-note]")).not.toBeNull();
        expect(find("[data-seen]")).toBeNull();
    });
});
