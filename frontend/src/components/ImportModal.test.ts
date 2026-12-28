import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { startImport, type ExamImport } from "@/api/imports";
import { i18n } from "@/i18n";

import ImportModal from "./ImportModal.vue";

vi.mock("@/api/imports", async (original) => ({
    ...(await original<typeof import("@/api/imports")>()),
    startImport: vi.fn(),
}));

const STARTED = { id: 3 } as ExamImport;
const EXAM = new File(["%PDF"], "exam.pdf", { type: "application/pdf" });
const SOURCE = new File(["\\documentclass"], "exam.tex", { type: "text/x-tex" });

let wrapper: VueWrapper | undefined;

async function openDialog(variantLabel: string | null = null): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(ImportModal, { formId: 8, variantLabel, open: true })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

async function drop(files: File[]): Promise<void> {
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { types: ["Files"], files } });
    document.querySelector("[data-drop-area]")?.dispatchEvent(event);
    await flushPromises();
}

describe("ImportModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(startImport).mockResolvedValue(STARTED);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("starts the import with the dropped files, each once, and closes with it", async () => {
        const dialog = await openDialog();
        expect(button("Start import").attributes("disabled")).toBeDefined();

        await drop([EXAM, SOURCE, EXAM]);
        await button("Start import").trigger("click");
        await flushPromises();

        expect(startImport).toHaveBeenCalledWith(8, [EXAM, SOURCE]);
        expect(dialog.findComponent(ImportModal).emitted("close")).toEqual([[STARTED]]);
    });

    it("says which variant the exercises go into", async () => {
        await openDialog("B");
        expect(document.body.textContent).toContain(
            "Adds the exercises after the existing ones of variant B.",
        );
    });

    it("names the file a refusal is about and stays open", async () => {
        vi.mocked(startImport).mockRejectedValue(
            new ApiError("import_file_unreadable", [], "exam.pdf: not a PDF"),
        );
        const dialog = await openDialog();

        await drop([EXAM]);
        await button("Start import").trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain("exam.pdf: A file couldn't be read.");
        expect(dialog.findComponent(ImportModal).emitted("close")).toBeUndefined();
    });
});
