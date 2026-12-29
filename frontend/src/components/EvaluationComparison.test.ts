import UApp from "@nuxt/ui/components/App.vue";
import USelect from "@nuxt/ui/components/Select.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { defineComponent, h, type Component } from "vue";

import type { ComparedAnswer, Evaluation } from "@/api/evaluation";
import type { Student } from "@/api/students";
import { i18n } from "@/i18n";

import AnswerResultPanel from "./AnswerResultPanel.vue";
import EvaluationComparison from "./EvaluationComparison.vue";

const STUDENTS: Student[] = [
    { id: 1, class_id: 1, last_name: "Müller", first_name: "Anna", left_at: null },
    { id: 2, class_id: 1, last_name: "Keller", first_name: "Ben", left_at: null },
];

function compared(sheet: number, exercise: number, teacher: number, ai: number): ComparedAnswer {
    return {
        answer: {
            sheet_id: sheet,
            copy_id: sheet,
            copy_number: sheet,
            pseudonym: `P${String(sheet)}`,
            student: { id: 1, last_name: "Müller", first_name: "Anna" },
            state: "graded",
            points: ai,
            flags: [],
            warnings: [],
            parts: [],
            own: false,
            vetoed: false,
            example: false,
            released: false,
        },
        exercise_id: exercise,
        teacher_points: teacher,
        ai_points: ai,
        difference: ai - teacher,
        point_step: 0.5,
    };
}

const EVALUATION: Evaluation = {
    overall: { pairs: 4, mean_absolute_difference: 0.75, within_one_step: 0.5, bias: 0.25 },
    exercises: [
        {
            exercise_id: 11,
            metrics: { pairs: 2, mean_absolute_difference: 0.5, within_one_step: 0.5, bias: 0.5 },
            ai_missing: 1,
            teacher_missing: 0,
        },
        {
            exercise_id: 12,
            metrics: { pairs: 2, mean_absolute_difference: 1, within_one_step: 0.5, bias: 0 },
            ai_missing: 0,
            teacher_missing: 2,
        },
    ],
    students: [
        {
            student_id: 1,
            teacher_points: 6,
            ai_points: 7,
            teacher_mark: 4,
            ai_mark: 4.5,
            mark_difference: 0.5,
        },
        {
            student_id: 2,
            teacher_points: 6,
            ai_points: 4,
            teacher_mark: 4,
            ai_mark: 3,
            mark_difference: -1,
        },
    ],
    marks: { pairs: 2, mean_absolute_difference: 0.75, within_one_step: 0.5, bias: -0.25 },
    incomplete_students: 1,
    answers: [
        compared(1, 11, 2, 2),
        compared(2, 11, 2, 3),
        compared(3, 12, 4, 2),
        compared(4, 12, 1, 1),
    ],
};

let wrapper: VueWrapper | undefined;

async function mountedFilter(): Promise<VueWrapper> {
    if (!wrapper) {
        throw new Error("not mounted");
    }
    await flushPromises();
    return wrapper;
}

async function mountComparison(evaluation: Evaluation = EVALUATION): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(EvaluationComparison, {
                        evaluation,
                        students: STUDENTS,
                        headings: new Map([
                            [11, "1"],
                            [12, "2"],
                        ]),
                        maxPoints: new Map([
                            [11, 4],
                            [12, 6],
                        ]),
                    }),
                ),
        ),
        {
            global: {
                plugins: [i18n, ui],
                // The charts draw with SVG measurements jsdom doesn't have.
                stubs: { PointsScatter: true, DifferenceHistogram: true },
            },
            attachTo: document.body,
        },
    );
    await flushPromises();
    return wrapper;
}

/** The element's text, its pieces joined with spaces (as a reader sees them). */
function words(element: Element | null): string {
    if (!element) {
        return "";
    }
    const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
    const pieces: string[] = [];
    while (walker.nextNode()) {
        const piece: string = (walker.currentNode.textContent ?? "").trim();
        if (piece) {
            pieces.push(piece);
        }
    }
    return pieces.join(" ").replace(/\s+/g, " ");
}

function text(selector: string): string {
    return words(document.querySelector(selector));
}

/** The disagreements listed, by answer sheet id. */
function listed(): string[] {
    return [...document.querySelectorAll("[data-disagreement]")].map(
        (item) => item.getAttribute("data-disagreement") ?? "",
    );
}

describe("EvaluationComparison", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
    });

    it("shows the four numbers, the exercises and why answers aren't compared", async () => {
        await mountComparison();
        expect(text("[data-tile='difference']")).toContain("0.75 points");
        expect(text("[data-tile='withinStep']")).toContain("50% of 4 answers");
        expect(text("[data-tile='bias']")).toContain("+0.25 points the AI gives more");
        expect(text("[data-tile='marks']")).toContain("50% of 2 students within half a mark");
        expect(text("[data-exercise='11'] [data-ai-missing]")).toBe("1 without an AI grade");
        expect(text("[data-exercise='12'] [data-teacher-missing]")).toBe("2 without your points");
        expect(text("[data-incomplete]")).toContain("1 student isn't listed");
    });

    it("lists the students by their mark gap, both marks as text", async () => {
        await mountComparison();
        const rows: string[] = [...document.querySelectorAll("[data-marks]")].map(words);
        expect(rows).toEqual(["Keller Ben 4 3 -1", "Müller Anna 4 4.5 +0.5"]);
    });

    it("lists the disagreements of the exercise chosen, furthest apart first", async () => {
        await mountComparison();
        expect(listed()).toEqual(["3", "2"]);
        expect(text("[data-disagreement='3']")).toContain("Yours 4 · AI 2");

        const filter = (await mountedFilter()).findComponent(USelect);
        filter.vm.$emit("update:modelValue", "11");
        await flushPromises();
        expect(listed()).toEqual(["2"]);
    });

    it("tells the page when an answer was graded again from its panel", async () => {
        const comparison = await mountComparison();
        comparison.findComponent(AnswerResultPanel as Component).vm.$emit("changed");
        expect(
            comparison.findComponent(EvaluationComparison as Component).emitted("changed"),
        ).toHaveLength(1);
    });

    it("says so when the AI gave exactly the teacher's points", async () => {
        await mountComparison({
            ...EVALUATION,
            answers: [compared(1, 11, 2, 2)],
        });
        expect(document.querySelector("[data-no-disagreements]")).not.toBeNull();
    });
});
