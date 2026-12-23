import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import type { Exam } from "@/api/exams";
import { fetchJob, type Job } from "@/api/jobs";
import { fetchScans, type ScanPage, type Scans, type ScanUpload } from "@/api/scans";
import { i18n } from "@/i18n";

import ScansPanel from "./ScansPanel.vue";

vi.mock("@/api/scans", async (original) => ({
    ...(await original<typeof import("@/api/scans")>()),
    fetchScans: vi.fn(),
    uploadScans: vi.fn(),
}));
vi.mock("@/api/jobs", async (original) => ({
    ...(await original<typeof import("@/api/jobs")>()),
    fetchJob: vi.fn(),
}));

const EXAM = {
    id: 5,
    status: "ingest",
    course: {
        id: 1,
        term: "2026/27",
        school_class: { id: 1, name: "INF23a", archived_at: null },
        module: { id: 1, code: "m319", name: null, archived_at: null },
    },
    forms: [{ id: 2, kind: "class", label: null }],
} as unknown as Exam;

function page(id: number, copy: number | null, extra: Partial<ScanPage> = {}): ScanPage {
    return {
        id,
        upload_id: 1,
        copy_id: copy,
        source_index: id - 1,
        rotation: 0,
        rendered: true,
        width: 1655,
        height: 2339,
        empty: false,
        set_aside: false,
        auto_rotated: false,
        image_url: `/api/pages/${String(id)}/image`,
        thumbnail_url: `/api/pages/${String(id)}/thumbnail`,
        ...extra,
    };
}

function upload(id: number, extra: Partial<ScanUpload> = {}): ScanUpload {
    return {
        id,
        form_id: null,
        kind: "stack",
        original_name: "stack.pdf",
        page_count: 7,
        status: "ready",
        job_id: 3,
        split_method: "first_pages",
        created_at: "2026-12-24T08:00:00Z",
        ...extra,
    };
}

/** A small messy stack: copy 2 has an extra sheet, one page lay upside down, one is empty;
 * 3 copies for 4 students. */
const MESSY: Scans = {
    pages_per_copy: 2,
    students: 4,
    uploads: [upload(1)],
    copies: [
        { id: 10, form_id: null, page_ids: [1, 2] },
        { id: 11, form_id: null, page_ids: [3, 4, 5] },
        { id: 12, form_id: null, page_ids: [7] },
    ],
    pages: [
        page(1, 10),
        page(2, 10, { rotation: 180, auto_rotated: true }),
        page(3, 11),
        page(4, 11),
        page(5, 11),
        page(6, null, { empty: true, set_aside: true }),
        page(7, 12),
    ],
    warnings: [
        { code: "copy_page_count", ids: [11, 12], count: 2 },
        { code: "fewer_copies", ids: [], count: 1 },
    ],
};

let wrapper: VueWrapper | undefined;

async function mountPanel(scans: Scans): Promise<VueWrapper> {
    vi.mocked(fetchScans).mockResolvedValue(scans);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(
                        ScansPanel,
                        { exam: EXAM },
                        {
                            actions: ({ hasScans }: { hasScans: boolean }) =>
                                h("span", { "data-has-scans": String(hasScans) }),
                        },
                    ),
                ),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

describe("ScansPanel", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        localStorage.clear();
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("sums up the copies and pages, and tells the actions that there are scans", async () => {
        const panel = await mountPanel(MESSY);

        const summary: string = panel.get("[data-summary]").text();
        expect(summary).toContain("3 copies");
        expect(summary).toContain("7 pages");
        expect(summary).toContain("1 set aside");
        expect(summary).toContain("1 turned");
        expect(panel.get("[data-pages-per-copy]").text()).toBe("2 pages per copy");
        expect(panel.get("[data-has-scans]").attributes("data-has-scans")).toBe("true");
    });

    it("warns about copies with another page count, missing copies and turned pages", async () => {
        const panel = await mountPanel(MESSY);

        const count: string = panel.get("[data-warning='copy_page_count']").text();
        expect(count).toContain("Not 2 pages, as printed:");
        expect(count).toContain("Copy 2 (3 pages)");
        expect(count).toContain("Copy 3 (1 page)");
        expect(panel.get("[data-warning='copies']").text()).toContain(
            "1 copy fewer than students in the class (4)",
        );
        expect(panel.get("[data-warning='turned']").text()).toContain("TRACE turned 1 page");
    });

    it("shows the copies in the strip with their marks", async () => {
        const panel = await mountPanel(MESSY);

        const copies = panel.findAll("[data-copy]");
        expect(copies.map((c) => c.find("header").text())).toEqual([
            "Copy 1",
            "Copy 2 3 pages", // not 2, as printed
            "Copy 3 1 page",
        ]);
        expect(panel.findAll("[data-mismatch]")).toHaveLength(2);
        expect(panel.findAll("[data-turned]")).toHaveLength(1);
        expect(panel.findAll("[data-set-aside]")).toHaveLength(1); // the empty page after copy 2
        expect(copies[1]?.findAll("[data-page]")).toHaveLength(4); // 3 pages + the empty one
    });

    it("remembers the page size", async () => {
        const panel = await mountPanel(MESSY);
        const large = panel.findAll("button[role='tab']").find((tab) => tab.text() === "L");
        await large?.trigger("mousedown", { button: 0 });
        await flushPromises();
        expect(localStorage.getItem("trace-strip-size")).toBe("l");
        expect(panel.get("[data-page='1'] img").attributes("src")).toBe("/api/pages/1/image");
    });

    it("shows a job's progress instead of the pages while they're prepared", async () => {
        vi.mocked(fetchJob).mockResolvedValue({
            id: 3,
            status: "running",
            done: 2,
            total: 7,
        } as Job);
        const panel = await mountPanel({
            ...MESSY,
            uploads: [upload(1, { status: "processing", split_method: null })],
            copies: [],
            pages: MESSY.pages.map((p) => ({ ...p, copy_id: null })),
            warnings: [],
        });

        expect(panel.text()).toContain("Preparing the pages of stack.pdf");
        expect(panel.text()).toContain("2 / 7");
        expect(panel.findAll("[data-copy]")).toHaveLength(0);
        const remove = panel.get("[data-upload] button");
        expect(remove.attributes("disabled")).toBeDefined(); // not while it's prepared
    });

    it("opens the upload dialog from the empty drop zone, asking the pages per copy again", async () => {
        const panel = await mountPanel({
            ...MESSY,
            uploads: [],
            pages: [],
            copies: [],
            warnings: [],
        });
        expect(panel.find("[data-pages-per-copy]").exists()).toBe(false); // asked in the dialog

        await panel.get("[data-upload-zone]").trigger("click");
        await flushPromises();

        expect(document.querySelector("[role='dialog']")?.textContent).toContain("Pages per copy");
        const field = document.querySelector<HTMLInputElement>(
            "[role='dialog'] input[inputmode='decimal']",
        );
        expect(field?.value).toBe("2"); // the exam's value so far
    });

    it("doesn't ask the pages per copy while the exam has uploads", async () => {
        const panel = await mountPanel(MESSY);
        await panel
            .findAll("button")
            .find((b) => b.text() === "Upload scans")
            ?.trigger("click");
        await flushPromises();

        expect(document.querySelector("[role='dialog']")?.textContent).not.toContain(
            "Pages per copy",
        );
    });

    it("opens the upload dialog with PDFs dropped anywhere on the page", async () => {
        await mountPanel({ ...MESSY, uploads: [], pages: [], copies: [], warnings: [] });
        expect(document.body.textContent).toContain("drop PDF files anywhere on this page");

        const drop = new Event("drop", { bubbles: true, cancelable: true });
        const files = [new File(["%PDF"], "stack.pdf", { type: "application/pdf" })];
        Object.defineProperty(drop, "dataTransfer", { value: { types: ["Files"], files } });
        window.dispatchEvent(drop);
        await flushPromises();

        expect(drop.defaultPrevented).toBe(true); // the browser doesn't open the PDF
        expect(document.body.textContent).toContain("Upload scans");
        expect(document.body.textContent).toContain("stack.pdf");
    });
});
