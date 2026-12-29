import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import type { Exam } from "@/api/exams";
import { fetchExerciseAnswers, fetchResults, type ExerciseResult } from "@/api/grading";
import { fetchReview } from "@/api/review";
import { i18n } from "@/i18n";

import GradingResults from "./GradingResults.vue";

vi.mock("@/api/grading");
vi.mock("@/api/review");

function result(id: number, changes: Partial<ExerciseResult> = {}): ExerciseResult {
    return {
        exercise_id: id,
        form_id: 1,
        label: String(id),
        title: null,
        max_points: 4,
        answers: 3,
        graded: 3,
        flagged: 0,
        by_hand: 0,
        blank: 0,
        stale: 0,
        open: 0,
        mean_points: 2.5,
        cohort: "done",
        observations: 0,
        ...changes,
    };
}

function exam(variants: boolean, changes: Partial<Exam> = {}): Exam {
    const forms = variants
        ? [
              { id: 1, kind: "variant", label: "A" },
              { id: 2, kind: "variant", label: "B" },
          ]
        : [{ id: 1, kind: "class", label: null }];
    return { id: 3, forms, ...changes } as unknown as Exam;
}

let wrapper: VueWrapper | undefined;

async function mountResults(variants = false, changes: Partial<Exam> = {}): Promise<void> {
    vi.mocked(fetchResults).mockResolvedValue([
        result(1, { flagged: 1, by_hand: 1, graded: 1, blank: 1 }),
        result(2, { form_id: variants ? 2 : 1, mean_points: null, graded: 0, open: 3 }),
    ]);
    vi.mocked(fetchExerciseAnswers).mockImplementation((id) =>
        Promise.resolve({
            exercise_id: id,
            label: String(id),
            title: null,
            max_points: 4,
            answers: [],
            cohort: "too_few",
            observations: [],
        }),
    );
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () => h(GradingResults, { exam: exam(variants, changes), version: "" })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

function rows(): HTMLElement[] {
    return [...document.querySelectorAll<HTMLElement>("[data-exercise]")];
}

describe("GradingResults", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("lists each exercise with its average and counts", async () => {
        await mountResults();
        const [first, second] = rows();
        expect(first?.querySelector("[data-average]")?.textContent.trim()).toBe("2.5 / 4");
        expect(second?.querySelector("[data-average]")?.textContent.trim()).toBe("–");
        expect(first?.querySelector('[data-count="flagged"]')?.textContent.trim()).toBe("1");
        expect(second?.querySelector('[data-count="flagged"]')?.className).toContain("text-dimmed");
        // No exercise has an answer out of date: no such column.
        expect(document.querySelector('[data-count="stale"]')).toBeNull();
        expect(second?.querySelector('[data-count="open"]')?.textContent.trim()).toBe("3");
        expect(fetchExerciseAnswers).toHaveBeenCalledWith(1); // the first exercise's answers
    });

    it("shows another exercise's answers when its row is chosen", async () => {
        await mountResults();
        rows()[1]?.click();
        await flushPromises();
        expect(fetchExerciseAnswers).toHaveBeenLastCalledWith(2);
        expect(rows()[1]?.dataset.selected).toBe("true");
    });

    it("names the variant of each exercise in an exam with variants", async () => {
        await mountResults(true);
        expect(
            rows().map((r) => r.querySelector("td")?.textContent.replaceAll(/\s+/g, " ").trim()),
        ).toEqual(["A Exercise 1", "B Exercise 2"]);
    });

    it("loads the review only while a normal exam is reviewed", async () => {
        vi.mocked(fetchReview).mockResolvedValue({
            items: [],
            exercises: [],
            regrades: [],
            grading: [],
            copies: [],
            absent: [],
        });
        await mountResults(false, { status: "grading" });
        wrapper?.unmount();
        await mountResults(false, { status: "review", is_evaluation: true });
        expect(fetchReview).not.toHaveBeenCalled();
        wrapper?.unmount();

        await mountResults(false, { status: "review", is_evaluation: false });
        expect(fetchReview).toHaveBeenCalledWith(3);
    });
});
