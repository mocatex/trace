import UApp from "@nuxt/ui/components/App.vue";
import USelectMenu from "@nuxt/ui/components/SelectMenu.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, type Component } from "vue";

import { fetchCourses, type Course } from "@/api/courses";
import { ApiError } from "@/api/errors";
import { copyExam, suggestExamCode, type Exam, type ExamSummary } from "@/api/exams";
import { todayIso } from "@/format";
import { i18n } from "@/i18n";

import ExamModal from "./ExamModal.vue";

// No real requests: each test decides what the backend "answers".
vi.mock("@/api/courses");
vi.mock("@/api/exams");

const OLD_COURSE: Course = {
    id: 3,
    term: "2023/24",
    school_class: { id: 4, name: "INF21a", archived_at: "2024-07-01T08:00:00Z" },
    module: { id: 1, code: "m319", name: "Applikationen", archived_at: null },
};

/** Last year's final exam, of an archived class. */
const SOURCE: ExamSummary = {
    id: 12,
    title: "Schlussprüfung",
    exam_date: "2024-06-18",
    language: "de",
    is_evaluation: false,
    exam_code: "M319-INF21A-01",
    mode: "class",
    status: "final",
    course: OLD_COURSE,
    exercise_count: 3,
    empty_forms: 0,
    open_rubrics: 0,
    totals_differ: false,
    released: true,
    archived_at: null,
};

const THIS_YEAR: Course = {
    id: 7,
    term: "2026/27",
    school_class: { id: 1, name: "INF23a", archived_at: null },
    module: { id: 1, code: "m319", name: "Applikationen", archived_at: null },
};
const ARCHIVED_MODULE: Course = {
    id: 8,
    term: "2022/23",
    school_class: { id: 1, name: "INF23a", archived_at: null },
    module: { id: 2, code: "m226", name: null, archived_at: "2026-01-01T08:00:00Z" },
};

const copied = { id: 30, title: "Schlussprüfung" } as Exam; // only what the dialog passes on

let wrapper: VueWrapper | undefined;

/** The dialog as "Copy to course …" opens it, inside UApp. */
async function openCopyDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ExamModal, { source: SOURCE, open: true }))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

/** The course picker. (Its generic type hides `vm` from TypeScript, hence the cast.) */
function courseSelect(dialog: VueWrapper): VueWrapper {
    return dialog.findComponent(USelectMenu as Component);
}

/** The dialog is teleported to the end of the page, so it's searched there. */
function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

function inputs(): HTMLInputElement[] {
    return [...document.querySelectorAll<HTMLInputElement>("input")];
}

describe("ExamModal, copying", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(fetchCourses).mockResolvedValue([THIS_YEAR, ARCHIVED_MODULE]);
        vi.mocked(suggestExamCode).mockResolvedValue("M319-INF23A-04");
        vi.mocked(copyExam).mockResolvedValue(copied);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("starts with the source's title and says what is copied", async () => {
        const dialog = await openCopyDialog();

        expect(document.body.textContent).toContain("Copy M319-INF21A-01");
        expect(document.body.textContent).toContain("Rubrics arrive as drafts");
        expect(inputs().some((input) => input.value === "Schlussprüfung")).toBe(true);
        const { items } = courseSelect(dialog).props() as { items: { value: number }[] };
        expect(items.map((c) => c.value)).toEqual([7]); // not the course of an archived module
    });

    it("copies into the chosen course with the code suggested for it", async () => {
        const dialog = await openCopyDialog();

        courseSelect(dialog).vm.$emit("update:modelValue", 7); // INF23a's m319
        await flushPromises();
        expect(suggestExamCode).toHaveBeenCalledWith(7);
        await button("Copy").trigger("click");
        await flushPromises();

        expect(copyExam).toHaveBeenCalledWith(12, {
            course_id: 7,
            title: "Schlussprüfung",
            exam_date: todayIso(),
            exam_code: "M319-INF23A-04",
        });
        expect(dialog.findComponent(ExamModal).emitted("close")).toEqual([[copied]]);
    });

    it("shows why a copy was refused and stays open", async () => {
        vi.mocked(copyExam).mockRejectedValue(new ApiError("exam_code_taken"));
        const dialog = await openCopyDialog();

        courseSelect(dialog).vm.$emit("update:modelValue", 7);
        await flushPromises();
        await button("Copy").trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain(i18n.global.t("errors.exam_code_taken"));
        expect(dialog.findComponent(ExamModal).emitted("close")).toBeUndefined();
    });
});
