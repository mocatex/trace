import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import {
    fetchCalibration,
    removeExample,
    suggestExamples,
    swapExample,
    type Calibration,
    type CalibrationExample,
    type ExerciseCalibration,
} from "@/api/calibration";
import type { Exam } from "@/api/exams";
import { i18n } from "@/i18n";

import CalibrationCard from "./CalibrationCard.vue";

vi.mock("@/api/calibration");

function exam(status = "grading"): Exam {
    return {
        id: 5,
        status,
        settings: { calibration: true },
        archived_at: null,
        course: {
            id: 1,
            term: "2026/27",
            school_class: { id: 1, name: "INF23a", archived_at: null },
            module: { id: 1, code: "m319", name: null, archived_at: null },
        },
    } as unknown as Exam;
}

function example(id: number, points: number | null = null): CalibrationExample {
    return {
        id,
        answer: {
            sheet_id: 100 + id,
            copy_id: id,
            copy_number: id,
            pseudonym: `P${String(id)}`,
            student: null,
            state: "open",
            points: null,
            flags: [],
            warnings: [],
            parts: [{ page: 1, on_copy: true, picture_url: "/p", grid_url: "/g", frame: null }],
            own: false,
            vetoed: false,
            example: true,
            released: false,
        },
        graded: points !== null,
        total: points,
        points: points === null ? {} : { k1: points },
        comment: "",
    };
}

function exercise(
    id: number,
    examples: CalibrationExample[],
    changes: Partial<ExerciseCalibration> = {},
): ExerciseCalibration {
    return {
        exercise_id: id,
        form_id: 1,
        label: String(id),
        title: null,
        max_points: 4,
        point_step: 0.5,
        criteria: [{ id: "k1", description: "Right", max_points: 4 }],
        answers: 8,
        needed: true,
        ready: examples.length > 0 && examples.every((e) => e.graded),
        examples,
        ...changes,
    };
}

function calibration(...exercises: ExerciseCalibration[]): Calibration {
    return { on: true, exercises };
}

let wrapper: VueWrapper | undefined;

async function mountCard(status = "grading", onChanged = vi.fn()): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(CalibrationCard, { exam: exam(status), onChanged })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function all(selector: string): HTMLElement[] {
    return [...document.querySelectorAll<HTMLElement>(selector)];
}

describe("CalibrationCard", () => {
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("suggests examples by itself for exercises without, and says how many are ready", async () => {
        vi.mocked(fetchCalibration).mockResolvedValue(
            calibration(exercise(1, []), exercise(2, [], { needed: false, answers: 3 })),
        );
        vi.mocked(suggestExamples).mockResolvedValue(
            calibration(
                exercise(1, [example(1, 3), example(2), example(3)]),
                exercise(2, [], { needed: false, answers: 3 }),
            ),
        );
        await mountCard();
        expect(suggestExamples).toHaveBeenCalledWith(5);
        expect(all("[data-example]")).toHaveLength(3);
        expect(document.querySelector("[data-calibration-count]")?.textContent).toContain(
            "0 of 1 exercises ready",
        );
        const points: string[] = all("[data-example-points]").map((b) => b.textContent.trim());
        expect(points).toEqual(["3 / 4", "To grade", "To grade"]);
        expect(document.querySelector("[data-too-few]")?.textContent).toContain("exercise 2");
        expect(document.querySelector("[data-exercise-remark]")?.textContent).toContain(
            "2 of 3 to grade",
        );
    });

    it("swaps and removes examples, keeping at least 2", async () => {
        const onChanged = vi.fn();
        const three = calibration(exercise(1, [example(1), example(2), example(3)]));
        vi.mocked(fetchCalibration).mockResolvedValue(three);
        vi.mocked(swapExample).mockResolvedValue(example(1));
        vi.mocked(removeExample).mockResolvedValue();
        await mountCard("grading", onChanged);
        expect(suggestExamples).not.toHaveBeenCalled();

        all("[data-swap-example]")[0]?.click();
        await flushPromises();
        expect(swapExample).toHaveBeenCalledWith(1);
        expect(onChanged).toHaveBeenCalledTimes(1);

        vi.mocked(fetchCalibration).mockResolvedValue(
            calibration(exercise(1, [example(1), example(2)])),
        );
        all("[data-remove-example]")[2]?.click();
        await flushPromises();
        expect(removeExample).toHaveBeenCalledWith(3);
        expect(all("[data-remove-example]")).toHaveLength(0); // 2 left: none to remove
    });

    it("shows the examples without buttons once the exam is in the review", async () => {
        vi.mocked(fetchCalibration).mockResolvedValue(
            calibration(exercise(1, [example(1, 4), example(2, 2)])),
        );
        await mountCard("review");
        // Every exercise ready: one line, which a click unfolds.
        expect(all("[data-calibration-exercise]")).toHaveLength(0);
        expect(document.querySelector("[data-calibration-count]")?.textContent).toContain(
            "1 of 1 exercises ready",
        );
        all("[data-toggle-calibration]")[0]?.click();
        await flushPromises();
        // A ready exercise starts folded too, with its remark.
        expect(all("[data-example]")).toHaveLength(0);
        expect(document.querySelector("[data-exercise-remark]")?.textContent).toContain("Ready");
        all("[data-toggle-exercise]")[0]?.click();
        await flushPromises();
        expect(all("[data-example]")).toHaveLength(2);
        expect(all("[data-grade-example]")).toHaveLength(0);
    });

    it("shows nothing while the setting is off", async () => {
        vi.mocked(fetchCalibration).mockResolvedValue({ on: false, exercises: [] });
        await mountCard();
        expect(document.querySelector("[data-calibration]")).toBeNull();
    });
});
