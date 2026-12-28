import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { readPointsFile, saveReferencePoints, type PointsFile } from "@/api/evaluation";
import type { Student } from "@/api/students";
import { i18n } from "@/i18n";

import PointsFileModal from "./PointsFileModal.vue";

vi.mock("@/api/evaluation", async (original) => ({
    ...(await original<typeof import("@/api/evaluation")>()),
    readPointsFile: vi.fn(),
    saveReferencePoints: vi.fn(),
}));

const STUDENTS: Student[] = [
    { id: 1, class_id: 1, last_name: "Müller", first_name: "Anna", left_at: null },
    { id: 2, class_id: 1, last_name: "Keller", first_name: "Ben", left_at: null },
];
const FILE = new File(["Name;1\n"], "points.csv", { type: "text/csv" });

function read(changes: Partial<PointsFile> = {}): PointsFile {
    return {
        rows: [
            { line: 2, name: "Anna", points: { "11": 3.5 }, student_id: 1, sure: true },
            { line: 3, name: "Kelr", points: { "11": 4 }, student_id: 2, sure: false },
            { line: 4, name: "Zoe Stern", points: { "11": 1 }, student_id: null, sure: false },
        ],
        problems: [],
        ignored: ["Note"],
        missing: ["2"],
        ...changes,
    };
}

let wrapper: VueWrapper | undefined;

async function openWithFile(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(PointsFileModal, {
                        examId: 5,
                        students: STUDENTS,
                        headings: new Map([[11, "1"]]),
                        open: true,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { types: ["Files"], files: [FILE] } });
    document.querySelector("[data-drop-area]")?.dispatchEvent(event);
    await flushPromises();
    return wrapper;
}

function saveButton(): DOMWrapper<HTMLButtonElement> {
    const found = document.querySelector<HTMLButtonElement>("[data-save-points]");
    if (!found) {
        throw new Error("no save button");
    }
    return new DOMWrapper(found);
}

describe("PointsFileModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(saveReferencePoints).mockResolvedValue([]);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows each row with its student, and saves the matched ones", async () => {
        vi.mocked(readPointsFile).mockResolvedValue(read());
        const dialog = await openWithFile();

        expect(readPointsFile).toHaveBeenCalledWith(5, FILE);
        expect(document.querySelectorAll("[data-row]")).toHaveLength(3);
        expect(document.querySelector("[data-row='2']")?.textContent).toContain("1: 3.5");
        expect(document.querySelector("[data-missing]")?.textContent).toContain("2");
        expect(document.querySelector("[data-ignored]")?.textContent).toContain("Note");
        expect(document.querySelector("[data-skipped]")?.textContent).toContain(
            "1 row without a student isn't saved",
        );
        expect(saveButton().text()).toBe("Save points of 2 students");

        await saveButton().trigger("click");
        await flushPromises();
        expect(saveReferencePoints).toHaveBeenCalledWith(5, [
            { student_id: 1, points: { "11": 3.5 } },
            { student_id: 2, points: { "11": 4 } },
        ]);
        expect(dialog.findComponent(PointsFileModal).emitted("close")).toEqual([[[]]]);
    });

    it("lists the problems of a file and saves nothing", async () => {
        vi.mocked(readPointsFile).mockResolvedValue(
            read({
                rows: [],
                problems: [{ line: 4, reason: "too_many_points", column: "1", text: "9" }],
            }),
        );
        await openWithFile();
        const problems: string | undefined =
            document.querySelector("[data-file-problems]")?.textContent;
        expect(problems?.replace(/\s+/g, " ")).toContain(
            "Line 4: 1: 9 is more than the exercise has",
        );
        expect(saveButton().attributes("disabled")).toBeDefined();
    });
});
