import UApp from "@nuxt/ui/components/App.vue";
import USelect from "@nuxt/ui/components/Select.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";

import { editExam, type Exam } from "@/api/exams";
import { fetchMarkScale } from "@/api/marks";
import { i18n } from "@/i18n";

import ExamSettingsPanel from "./ExamSettingsPanel.vue";
import PointsInput from "./PointsInput.vue";

// No real requests: each test decides what the backend "answers".
vi.mock("@/api/exams");
vi.mock("@/api/marks");

/** A class exam with 50 points, in setup; a 6 needs the full total. */
const exam: Exam = {
    id: 5,
    title: "Test 3",
    exam_date: "2027-01-20",
    language: "de",
    is_evaluation: false,
    released: false,
    exam_code: "M319-INF23A-03",
    mode: "class",
    status: "setup",
    settings: {
        review_sample_percent: 5,
        show_sample_solution: false,
        cohort_pass: true,
        calibration: false,
        point_step: 0.5,
        address: "sie",
    },
    grade_scale: { kind: "swiss", points_for_top_mark: null },
    copied_from: null,
    archived_at: null,
    course: {
        id: 1,
        term: "2026/27",
        school_class: { id: 1, name: "INF23a", archived_at: null },
        module: { id: 1, code: "m319", name: null, archived_at: null },
    },
    forms: [
        {
            id: 9,
            kind: "class",
            label: null,
            marker_code: "M319-INF23A-03",
            added_late: false,
            in_preparation: false,
            released: false,
            total: 50,
            exercises: [],
        },
    ],
    exercise_count: 0,
    empty_forms: 1,
    open_rubrics: 0,
    totals_differ: false,
    review_done: false,
    progress: {
        copies: 0,
        uploads_not_ready: 0,
        exercises_without_region: 1,
        forms_without_name_box: 1,
        copies_without_student: 0,
        copies_without_variant: 0,
        students_missing: 0,
        absent: 0,
        copies_released: 0,
        reports_to_send: 0,
    },
};

let wrapper: VueWrapper | undefined;

async function openPanel(readOnly = false, codeLocked = false): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () => h(ExamSettingsPanel, { exam, readOnly, codeLocked, open: true })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

/** The "Points for a 6" field: the first points field in the panel. */
async function setPointsForSix(panel: VueWrapper, points: number | null): Promise<void> {
    panel.findComponent(PointsInput as Component).vm.$emit("update:modelValue", points);
    await flushPromises();
}

function saveButton(): HTMLButtonElement | undefined {
    return [...document.querySelectorAll("button")].find((b) => b.textContent.trim() === "Save");
}

describe("ExamSettingsPanel", () => {
    beforeEach(() => {
        vi.mocked(fetchMarkScale).mockResolvedValue({ points_needed: [], mark: null });
        vi.mocked(editExam).mockResolvedValue(exam);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
    });

    it("shows the points given next to the points for a 6, and saves them", async () => {
        const panel = await openPanel();
        expect(document.body.textContent).toContain("no points given");
        expect(saveButton()?.disabled).toBe(true); // nothing changed yet

        await setPointsForSix(panel, 48);
        expect(document.body.textContent).toContain("2 points given");
        saveButton()?.click();
        await flushPromises();

        expect(editExam).toHaveBeenCalledWith(
            5,
            expect.objectContaining({ grade_scale: { kind: "swiss", points_for_top_mark: 48 } }),
        );
    });

    it("offers Sie or du for German exams only, and saves the choice", async () => {
        const panel = await openPanel();
        /** The select that offers `value` (its generic type hides `props` from TypeScript). */
        const offering = (value: string): VueWrapper | undefined =>
            panel
                .findAllComponents(USelect as Component)
                .find((select) =>
                    (select.vm.$props as { items: { value: string }[] }).items.some(
                        (item) => item.value === value,
                    ),
                );
        expect(document.body.textContent).toContain("Address in German feedback");

        offering("du")?.vm.$emit("update:modelValue", "du");
        await flushPromises();
        saveButton()?.click();
        await flushPromises();
        expect(editExam).toHaveBeenCalledWith(
            5,
            expect.objectContaining({ settings: expect.objectContaining({ address: "du" }) }),
        );

        offering("en")?.vm.$emit("update:modelValue", "en");
        await flushPromises();
        expect(document.body.textContent).not.toContain("Address in German feedback");
    });

    it("stores the total itself as 'follow the total'", async () => {
        const panel = await openPanel();
        await setPointsForSix(panel, 50); // typed in, but the same as the total
        saveButton()?.click();
        await flushPromises();

        expect(editExam).toHaveBeenCalledWith(
            5,
            expect.objectContaining({ grade_scale: { kind: "swiss", points_for_top_mark: null } }),
        );
    });

    it("offers no Save when the exam can't be changed", async () => {
        await openPanel(true, true);
        expect(saveButton()).toBeUndefined();
        expect(document.body.textContent).toContain("grading has started");
    });

    it("locks only the code once the scans have started", async () => {
        await openPanel(false, true);
        const inputs: HTMLInputElement[] = [...document.querySelectorAll("input")];
        const code: HTMLInputElement | undefined = inputs.find((i) => i.value === exam.exam_code);
        const title: HTMLInputElement | undefined = inputs.find((i) => i.value === exam.title);
        expect([code?.disabled, title?.disabled]).toEqual([true, false]);
        expect(document.body.textContent).toContain("Locked since the scans started");
    });
});
