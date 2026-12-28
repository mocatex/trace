import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { importExamFile, type Exam } from "@/api/exams";
import { i18n } from "@/i18n";

import ExamFileModal from "./ExamFileModal.vue";

vi.mock("@/api/exams", async (original) => ({
    ...(await original<typeof import("@/api/exams")>()),
    importExamFile: vi.fn(),
}));

const IMPORTED = { id: 12, title: "Schlussprüfung" } as Exam;
const FILE = new File(["PK"], "M319-INF22A-01.trace.zip", { type: "application/zip" });

let wrapper: VueWrapper | undefined;

async function openDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ExamFileModal, { courseId: 4, open: true }))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function importButton(): DOMWrapper<HTMLButtonElement> {
    const found = document.querySelector<HTMLButtonElement>("[data-import]");
    if (!found) {
        throw new Error("no Import button");
    }
    return new DOMWrapper(found);
}

async function drop(files: File[]): Promise<void> {
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { types: ["Files"], files } });
    document.querySelector("[data-drop-area]")?.dispatchEvent(event);
    await flushPromises();
}

describe("ExamFileModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(importExamFile).mockResolvedValue(IMPORTED);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("imports the dropped file into the course and closes with the new exam", async () => {
        const dialog = await openDialog();
        expect(importButton().attributes("disabled")).toBeDefined();
        expect(document.querySelector("[data-course]")).toBeNull(); // the course is given

        await drop([FILE]);
        expect(document.querySelector("[data-file]")?.textContent).toBe(FILE.name);
        await importButton().trigger("click");
        await flushPromises();

        expect(importExamFile).toHaveBeenCalledWith(4, FILE);
        expect(dialog.findComponent(ExamFileModal).emitted("close")).toEqual([[IMPORTED]]);
    });

    it("stays open and says why when the file can't be used", async () => {
        vi.mocked(importExamFile).mockRejectedValue(new ApiError("exam_file_newer"));
        const dialog = await openDialog();

        await drop([FILE]);
        await importButton().trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain("written by a newer TRACE");
        expect(dialog.findComponent(ExamFileModal).emitted("close")).toBeUndefined();
    });
});
