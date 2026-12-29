import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import { fetchStudentMarks, type StudentMarks } from "@/api/gradebook";
import { editStudent } from "@/api/students";
import { i18n } from "@/i18n";

import StudentPanel from "./StudentPanel.vue";

vi.mock("@/api/gradebook");
vi.mock("@/api/students");

type Result = NonNullable<StudentMarks["courses"][number]["exams"][number]["result"]>;

const EXAM = {
    id: 1,
    code: "M319-01",
    title: "Test 1",
    exam_date: "2026-11-03",
    weight: 1,
    state: "final",
} as const;
const RESULT: Result = {
    copy_id: 11,
    points: 5,
    max_points: 8,
    mark: 4.13,
    final_report: true,
    contested: [{ label: "2", reason: "My loop is right", before: 2, after: 3 }],
    contested_open: 0,
};

function marks(id: number, changes: Partial<StudentMarks> = {}): StudentMarks {
    return {
        student: { id, last_name: `Muster${String(id)}`, first_name: "Kim" },
        left: false,
        school_class: { id: 3, name: "INF23a", archived_at: null },
        courses: [
            {
                id: 7,
                module_code: "m319",
                term: "2026/27",
                module: { average: 4.13, mark: 4 },
                missing: 1,
                exams: [
                    { exam: EXAM, result: RESULT },
                    {
                        exam: { ...EXAM, id: 2, state: "provisional" },
                        result: {
                            ...RESULT,
                            final_report: false,
                            contested: [],
                            contested_open: 2,
                        },
                    },
                    { exam: { ...EXAM, id: 3 }, result: null },
                    { exam: { ...EXAM, id: 4, state: "open" }, result: null },
                ],
            },
        ],
        ...changes,
    };
}

let wrapper: VueWrapper;
const shown = ref<number>();
const changed = vi.fn();

async function show(id: number): Promise<void> {
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    shown.value = id;
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(StudentPanel, {
                        modelValue: shown.value,
                        "onUpdate:modelValue": (value: number | undefined) => {
                            shown.value = value;
                        },
                        order: [1, 2],
                        onChanged: changed,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}
function get(selector: string): HTMLElement {
    const element = document.querySelector<HTMLElement>(selector);
    if (!element) {
        throw new Error(`No ${selector}`);
    }
    return element;
}
const text = (selector: string): string => get(selector).textContent.replaceAll(/\s+/g, " ").trim();
async function click(selector: string): Promise<void> {
    get(selector).click();
    await flushPromises();
}

describe("StudentPanel", () => {
    beforeAll(async () => {
        await import("@nuxt/ui/components/Toast.vue"); // loaded on first use otherwise
    });
    beforeEach(() => {
        vi.mocked(fetchStudentMarks).mockImplementation((id) => Promise.resolve(marks(id)));
    });
    afterEach(() => {
        wrapper.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows the marks, reports and contested exercises of every exam", async () => {
        await show(1);
        expect(text("[data-module]")).toBe("1 missingModule mark 4.13 4.0");
        expect(text("[data-exam='1'] [data-result]")).toBe("5 / 84.13");
        expect(text("[data-exam='1'] [data-contested]")).toBe("Exercise 2: My loop is right2 → 3");
        expect(get("[data-exam='1'] [data-report]").getAttribute("href")).toBe(
            "/api/copies/11/report",
        );
        expect(get("[data-exam='1'] [data-final-report]").getAttribute("href")).toBe(
            "/api/copies/11/final-report",
        );
        expect(text("[data-exam='2'] [data-contested-open]")).toBe(
            "2 exercises contested, still open",
        );
        expect(document.querySelector("[data-exam='2'] [data-final-report]")).toBeNull();
        expect(text("[data-exam='3'] [data-no-mark]")).toBe("Not written");
        expect(text("[data-exam='4'] [data-no-mark]")).toBe("No mark yet");
    });

    it("goes through the students of the list", async () => {
        await show(1);
        expect(get("[data-previous]").matches(":disabled")).toBe(true);
        await click("[data-next]");
        expect(shown.value).toBe(2);
        expect(document.body.textContent).toContain("Muster2 Kim");
        expect(get("[data-next]").matches(":disabled")).toBe(true);
    });

    it("corrects the name", async () => {
        await show(1);
        await click("[data-edit-name]");
        const field = document.querySelector<HTMLInputElement>(
            "[data-name-form] input[name=last_name]",
        );
        if (!field) {
            throw new Error("No field");
        }
        expect(field.value).toBe("Muster1");
        field.value = " Meister ";
        field.dispatchEvent(new Event("input"));
        await flushPromises();
        document.querySelector<HTMLFormElement>("[data-name-form]")?.requestSubmit();
        await flushPromises();
        expect(editStudent).toHaveBeenCalledExactlyOnceWith(1, {
            last_name: "Meister",
            first_name: "Kim",
        });
        expect(changed).toHaveBeenCalledOnce();
        expect(fetchStudentMarks).toHaveBeenCalledTimes(2);
        expect(document.querySelector("[data-name-form]")).toBeNull();
    });

    it("can't change the name in an archived class", async () => {
        vi.mocked(fetchStudentMarks).mockResolvedValue(
            marks(1, {
                school_class: { id: 3, name: "INF23a", archived_at: "2026-12-01T08:00:00Z" },
                courses: [],
            }),
        );
        await show(1);
        expect(get("[data-edit-name]").matches(":disabled")).toBe(true);
        expect(text("[data-student-panel]")).toBe("No exams yet.");
    });
});
