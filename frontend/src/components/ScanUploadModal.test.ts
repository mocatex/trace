import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { uploadScans, type Scans } from "@/api/scans";
import { i18n } from "@/i18n";

import ScanUploadModal from "./ScanUploadModal.vue";

vi.mock("@/api/scans", async (original) => ({
    ...(await original<typeof import("@/api/scans")>()),
    uploadScans: vi.fn(),
}));

const SCANS = { uploads: [], pages: [], copies: [], warnings: [] } as unknown as Scans;
const STACK = new File(["%PDF"], "stack.pdf", { type: "application/pdf" });
const ANNA = new File(["%PDF"], "anna.pdf", { type: "application/pdf" });
const PHOTO = new File(["jpg"], "photo.jpg", { type: "image/jpeg" });

let wrapper: VueWrapper | undefined;

interface Options {
    variants?: { id: number; label: string }[];
    askPagesPerCopy?: boolean;
    pagesPerCopy?: number | null;
    files?: File[];
}

async function openDialog(options: Options = {}): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(ScanUploadModal, {
                        examId: 5,
                        variants: options.variants ?? [],
                        askPagesPerCopy: options.askPagesPerCopy ?? false,
                        pagesPerCopy: options.pagesPerCopy ?? null,
                        files: options.files,
                        open: true,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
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

function radio(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll<HTMLLabelElement>("label")].find(
        (l) => l.textContent.trim() === label,
    );
    const id = found?.getAttribute("for");
    const input = id ? document.getElementById(id) : null;
    if (!(input instanceof HTMLButtonElement)) {
        throw new Error(`no choice "${label}"`);
    }
    return new DOMWrapper(input);
}

async function drop(files: File[]): Promise<void> {
    const area = document.querySelector("[data-drop-area]");
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { types: ["Files"], files } });
    area?.dispatchEvent(event);
    await flushPromises();
}

async function type(text: string): Promise<void> {
    const input = document.querySelector<HTMLInputElement>("input[inputmode='decimal']");
    if (!input) {
        throw new Error("no number field");
    }
    await new DOMWrapper(input).setValue(text);
    await flushPromises();
}

describe("ScanUploadModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(uploadScans).mockResolvedValue(SCANS);
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("uploads a dropped stack with the pages per copy of the exam's first upload", async () => {
        const dialog = await openDialog({ askPagesPerCopy: true, files: [STACK] });

        expect(document.body.textContent).toContain("stack.pdf");
        expect(button("Upload 1 file").attributes("disabled")).toBeDefined(); // pages missing
        await type("3");
        await button("Upload 1 file").trigger("click");
        await flushPromises();

        expect(uploadScans).toHaveBeenCalledWith(5, {
            files: [STACK],
            kind: "stack",
            formId: null,
            pagesPerCopy: 3,
            dropRegions: false, // no regions in the way (see useFewerPages)
        });
        expect(dialog.findComponent(ScanUploadModal).emitted("close")).toEqual([[SCANS]]);
    });

    it("asks the pages per copy again once every upload was deleted, starting with the old value", async () => {
        await openDialog({ askPagesPerCopy: true, pagesPerCopy: 3, files: [STACK] });

        const field = document.querySelector<HTMLInputElement>("input[inputmode='decimal']");
        expect(field?.value).toBe("3");
        await type("4");
        await button("Upload 1 file").trigger("click");
        await flushPromises();

        expect(vi.mocked(uploadScans).mock.calls[0]?.[1]).toMatchObject({ pagesPerCopy: 4 });
    });

    it("suggests one PDF per student for several files and leaves out what isn't a PDF", async () => {
        await openDialog({ files: [ANNA, PHOTO, STACK, ANNA] });

        expect(document.body.textContent).toContain("Only PDF files can be uploaded.");
        expect(document.body.textContent).not.toContain("photo.jpg");
        await button("Upload 2 files").trigger("click"); // anna.pdf once
        await flushPromises();

        expect(vi.mocked(uploadScans).mock.calls[0]?.[1]).toMatchObject({
            files: [ANNA, STACK],
            kind: "per_student",
            pagesPerCopy: null, // set already: not asked again
        });
    });

    it("needs the variant of an exam with variants, or 'mixed'", async () => {
        await openDialog({
            variants: [
                { id: 8, label: "A" },
                { id: 9, label: "B" },
            ],
        });
        await drop([STACK]);
        expect(button("Upload 1 file").attributes("disabled")).toBeDefined();

        await radio("Variant B").trigger("click");
        await flushPromises();
        await button("Upload 1 file").trigger("click");
        await flushPromises();
        expect(vi.mocked(uploadScans).mock.calls[0]?.[1]).toMatchObject({ formId: 9 });

        await radio("Mixed (chosen per copy later)").trigger("click");
        await flushPromises();
        await button("Upload 1 file").trigger("click");
        await flushPromises();
        expect(vi.mocked(uploadScans).mock.calls[1]?.[1]).toMatchObject({ formId: null });
    });

    it("shows digital exams as coming soon, not choosable yet", async () => {
        await openDialog({ files: [STACK] });
        // A card is one label around its radio, name and description.
        const card = [...document.querySelectorAll("[data-slot='item']")].find((item) =>
            item.textContent.includes("Digital exam"),
        );
        expect(card?.querySelector("button[role='radio']")?.hasAttribute("disabled")).toBe(true);
        expect(card?.textContent).toContain("Coming soon");
    });

    it("shows why an upload was refused and stays open", async () => {
        vi.mocked(uploadScans).mockRejectedValue(new ApiError("scan_unreadable"));
        const dialog = await openDialog({ files: [STACK] });

        await button("Upload 1 file").trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain(i18n.global.t("errors.scan_unreadable"));
        expect(dialog.findComponent(ScanUploadModal).emitted("close")).toBeUndefined();
    });
});
