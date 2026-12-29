import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type DOMWrapper, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import {
    fetchGradebook,
    setExamWeight,
    type Gradebook,
    type GradebookExam,
    type GradebookRow,
} from "@/api/gradebook";
import { i18n } from "@/i18n";

import CourseGradebook from "./CourseGradebook.vue";

vi.mock("@/api/gradebook", () => ({ fetchGradebook: vi.fn(), setExamWeight: vi.fn() }));

function exam(id: number, changes: Partial<GradebookExam> = {}): GradebookExam {
    return {
        id,
        code: `M319-0${String(id)}`,
        title: `Test ${String(id)}`,
        exam_date: "2026-11-03",
        weight: 1,
        state: "final",
        ...changes,
    };
}
function row(id: number, name: string, changes: Partial<GradebookRow> = {}): GradebookRow {
    return {
        student: { id, last_name: name, first_name: "Kim" },
        left: false,
        marks: { 1: 4.13, 2: 5.06 },
        module: { average: 4.6, mark: 4.5 },
        missing: 0,
        ...changes,
    };
}
const BOOK: Gradebook = {
    exams: [exam(1), exam(2, { state: "provisional", weight: 2 }), exam(3, { state: "open" })],
    rows: [
        row(1, "Berg"),
        row(2, "Muster", { marks: { 1: 4 }, module: { average: 4, mark: 4 }, missing: 1 }),
        row(3, "Zeller", { left: true, marks: {}, module: null }),
    ],
};

let wrapper: VueWrapper;
async function show(book: Gradebook, readOnly = false): Promise<void> {
    vi.mocked(fetchGradebook).mockResolvedValue(book);
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(CourseGradebook, { courseId: 7, readOnly }))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}
const text = (element: Pick<DOMWrapper<Element>, "text">): string =>
    element.text().replaceAll(/\s+/g, " ");

afterEach(() => {
    wrapper.unmount();
    document.body.innerHTML = "";
    vi.clearAllMocks();
    vi.unstubAllGlobals();
});

describe("CourseGradebook", () => {
    it("shows every mark and the module mark with its exact average", async () => {
        await show(BOOK);
        expect(wrapper.findAll("[data-row='1'] td").map(text)).toEqual([
            "4.13",
            "5.06",
            "",
            "4.604.5",
        ]);
        expect(wrapper.findAll("[data-row='2'] td").map(text)).toEqual([
            "4.00",
            "–",
            "",
            "1 missing4.004.0",
        ]);
        expect(text(wrapper.get("[data-row='3'] th"))).toContain("Zeller Kim");
        expect(text(wrapper.get("[data-row='3'] [data-module]"))).toBe("");
    });

    it("marks provisional marks, and module marks made from one", async () => {
        await show(BOOK);
        const dashed = (id: number): string[] =>
            wrapper.findAll(`[data-row='${String(id)}'] .border-dashed`).map(text);
        expect(dashed(1)).toEqual(["5.06", "4.5"]);
        expect(dashed(2)).toEqual([]);
        expect(wrapper.find("[data-legend]").exists()).toBe(true);
    });

    it("changes an exam's weight in its heading", async () => {
        await show(BOOK);
        const button = wrapper.get("[data-exam='2'] [data-weight]");
        expect(button.text()).toBe("× 2");
        vi.mocked(setExamWeight).mockResolvedValue({ ...BOOK, exams: [exam(1)] });
        await button.trigger("click");
        await flushPromises();
        const field = document.querySelector<HTMLInputElement>("[data-weight-form] input");
        if (!field) {
            throw new Error("No field");
        }
        field.value = "3";
        field.dispatchEvent(new Event("input"));
        await flushPromises();
        document.querySelector<HTMLFormElement>("[data-weight-form]")?.requestSubmit();
        await flushPromises();
        expect(setExamWeight).toHaveBeenCalledExactlyOnceWith(2, 3);
        expect(wrapper.findAll("[data-exam]")).toHaveLength(1);
    });

    it("copies the module marks in the table's order", async () => {
        await show(BOOK);
        const writeText = vi.fn().mockResolvedValue(undefined);
        vi.stubGlobal("navigator", { clipboard: { writeText }, userAgent: "" });
        await wrapper.get("[data-copy]").trigger("click");
        expect(writeText).toHaveBeenCalledExactlyOnceWith("4.5\n4.0\n");
    });

    it("isn't there without exams, and can't be changed when archived", async () => {
        await show({ exams: [], rows: [] });
        expect(wrapper.find("[data-gradebook]").exists()).toBe(false);
        wrapper.unmount();
        await show(BOOK, true);
        expect(wrapper.find("[data-weight]").exists()).toBe(false);
    });
});
