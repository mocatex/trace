import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { importStudents } from "@/api/students";
import { i18n } from "@/i18n";

import ImportStudentsModal from "./ImportStudentsModal.vue";

vi.mock("@/api/students"); // no real requests: the test decides what the backend "answers"

const LIST = "Müller, Anna\nKeller Ben\nRossi, Luca";
const PREVIEW = {
    students: [
        { line: 1, last_name: "Müller", first_name: "Anna" },
        { line: 3, last_name: "Rossi", first_name: "Luca" },
    ],
    problems: [{ line: 2, text: "Keller Ben", reason: "format" as const }],
    created: 0,
};

let wrapper: VueWrapper | undefined;

async function openDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(ImportStudentsModal, { classId: 3, open: true })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

/** The dialog is teleported to the end of the page, so it's searched there. */
function addButton(): HTMLButtonElement {
    const found = [...document.querySelectorAll("button")].find((b) =>
        b.textContent.trim().startsWith("Add"),
    );
    if (!found) {
        throw new Error("no Add button");
    }
    return found;
}

async function paste(text: string): Promise<void> {
    const box = document.querySelector("textarea");
    if (!box) {
        throw new Error("no text box");
    }
    await new DOMWrapper(box).setValue(text);
    await vi.advanceTimersByTimeAsync(300); // the preview waits until typing pauses
    await flushPromises();
}

describe("ImportStudentsModal", () => {
    beforeEach(() => {
        vi.useFakeTimers();
        vi.mocked(importStudents).mockImplementation((_classId, _text, dryRun) =>
            Promise.resolve(dryRun ? PREVIEW : { ...PREVIEW, created: 2 }),
        );
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
        vi.useRealTimers();
    });

    it("previews the pasted list without saving, with the reason for skipped lines", async () => {
        await openDialog();
        expect(addButton().disabled).toBe(true);

        await paste(LIST);

        expect(importStudents).toHaveBeenCalledExactlyOnceWith(3, LIST, true); // a dry run
        const text: string = document.body.textContent;
        expect(text).toContain("2 students will be added");
        expect(text).toContain("Rossi");
        expect(text).toContain("1 line is skipped");
        expect(text).toContain("not readable");
        expect(addButton().textContent.trim()).toBe("Add 2 students");
        expect(addButton().disabled).toBe(false);
    });

    it("adds the students and closes with how many were added", async () => {
        const dialog = await openDialog();
        await paste(LIST);

        addButton().click();
        await flushPromises();

        expect(importStudents).toHaveBeenLastCalledWith(3, LIST, false);
        expect(dialog.findComponent(ImportStudentsModal).emitted("close")).toEqual([[2]]);
    });

    it("can't add while the preview is not up to date", async () => {
        await openDialog();
        await paste(LIST);

        const box = document.querySelector("textarea");
        if (!box) {
            throw new Error("no text box");
        }
        await new DOMWrapper(box).setValue(`${LIST}\nNeu, Nora`); // typing, no pause yet

        expect(addButton().disabled).toBe(true);
    });
});
