import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import { ApiError } from "@/api/errors";
import type { Exam } from "@/api/exams";
import { fetchJob, type Job } from "@/api/jobs";
import {
    arrangeStrip,
    deleteUploads,
    fetchScans,
    type ScanPage,
    type Scans,
    type ScanUpload,
    type StripIn,
} from "@/api/scans";
import { useConfirm } from "@/composables/useConfirm";
import { i18n } from "@/i18n";

import ScansPanel from "./ScansPanel.vue";

vi.mock("@/api/scans", async (original) => ({
    ...(await original<typeof import("@/api/scans")>()),
    fetchScans: vi.fn(),
    uploadScans: vi.fn(),
    arrangeStrip: vi.fn(),
    deleteUploads: vi.fn(),
}));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: vi.fn() }));
const confirm = vi.fn<(options: { title: string; description: string }) => Promise<boolean>>();
vi.mocked(useConfirm).mockReturnValue(confirm);
vi.mock("@/api/jobs", async (original) => ({
    ...(await original<typeof import("@/api/jobs")>()),
    fetchJob: vi.fn(),
}));

const EXAM = {
    id: 5,
    status: "ingest",
    archived_at: null,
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
        arranged_by_hand: false,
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
        { id: 10, form_id: null, page_ids: [1, 2], graded: false, released: false },
        { id: 11, form_id: null, page_ids: [3, 4, 5], graded: false, released: false },
        { id: 12, form_id: null, page_ids: [7], graded: false, released: false },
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

/** The strips sent, in order. */
function sent(): StripIn[] {
    return vi.mocked(arrangeStrip).mock.calls.map(([, strip]) => strip);
}

/** The backend answers with the strip as sent (new copies get ids from 100 on). */
function answerAsSent(base: Scans = MESSY): void {
    let nextId = 100;
    vi.mocked(arrangeStrip).mockImplementation((_exam: number, strip: StripIn) => {
        const ids: number[] = strip.copies.map((copy) => copy.id ?? nextId++);
        const pages: ScanPage[] = strip.pages.map((item) => {
            const before = base.pages.find((p) => p.id === item.id);
            const copyId: number | null =
                item.copy_index === null ? null : (ids[item.copy_index] ?? null);
            return page(item.id, copyId, {
                ...before,
                rotation: item.rotation,
                copy_id: copyId,
                set_aside: copyId === null,
                auto_rotated: (before?.auto_rotated ?? false) && before?.rotation === item.rotation,
            });
        });
        return Promise.resolve({
            ...base,
            copies: ids.map((id) => ({
                id,
                form_id: null,
                page_ids: pages.filter((p) => p.copy_id === id).map((p) => p.id),
                graded: false,
                released: false,
            })),
            pages,
        });
    });
}

function pageButton(panel: VueWrapper, id: number): ReturnType<VueWrapper["get"]> {
    return panel.get(`[data-page="${String(id)}"]`);
}

/** The open dialog (dialogs render outside the panel). */
function dialog(): Element | null {
    return document.querySelector("[role='dialog']");
}

let wrapper: VueWrapper | undefined;

let router: Router;

async function mountPanel(scans: Scans, address: string = "/"): Promise<VueWrapper> {
    vi.mocked(fetchScans).mockResolvedValue(scans);
    await router.push(address);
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
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
    return wrapper;
}

describe("ScansPanel", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        localStorage.clear();
        router = createRouter({
            history: createMemoryHistory(),
            routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
        });
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("says before deleting an upload that its graded copies lose their grades", async () => {
        await import("@nuxt/ui/components/Toast.vue"); // loaded while time is real
        const graded: Scans = {
            ...MESSY,
            copies: MESSY.copies.map((c) => ({ ...c, graded: c.id === 11 })),
        };
        const panel = await mountPanel(graded);
        vi.mocked(deleteUploads).mockResolvedValue();
        confirm.mockResolvedValueOnce(true);
        vi.useFakeTimers(); // the deletion waits for the Undo toast's 10 seconds
        try {
            await panel.get("[data-upload] button[aria-label='Delete']").trigger("click");
            await flushPromises();
            expect(confirm.mock.calls[0]?.[0].description).toContain(
                "1 of its copies already has AI grades: those are deleted too.",
            );
            await vi.advanceTimersByTimeAsync(11_000);
            await flushPromises();
            expect(deleteUploads).toHaveBeenCalledWith([1], true);
        } finally {
            vi.useRealTimers();
        }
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

        expect(dialog()?.textContent).toContain("Pages per copy");
        const field = document.querySelector<HTMLInputElement>(
            "[role='dialog'] input[inputmode='decimal']",
        );
        expect(field?.value).toBe("2"); // the exam's value so far
    });

    it("opens the upload of a late scan by itself, as one PDF per student, only once", async () => {
        await mountPanel(MESSY, "/exams/5/scans?late=2");
        const chosen = document.querySelector(
            "[role='dialog'] [role='radio'][aria-checked='true']",
        );
        expect(chosen?.getAttribute("value")).toBe("per_student");
        expect(router.currentRoute.value.fullPath).toBe("/exams/5/scans"); // not again on a reload
    });

    it("doesn't ask the pages per copy while the exam has uploads", async () => {
        const panel = await mountPanel(MESSY);
        await panel
            .findAll("button")
            .find((b) => b.text() === "Upload scans")
            ?.trigger("click");
        await flushPromises();

        expect(dialog()?.textContent).not.toContain("Pages per copy");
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

    describe("changing the strip by hand", () => {
        it("turns the selected pages from the toolbar, and Cmd+Z undoes it", async () => {
            answerAsSent();
            const panel = await mountPanel(MESSY);

            await pageButton(panel, 3).trigger("click");
            await pageButton(panel, 4).trigger("click", { shiftKey: true });
            expect(panel.get("[data-strip-toolbar]").text()).toContain("2 pages selected");
            await panel.get("[aria-label='Turn right']").trigger("click");
            await flushPromises();

            const turned: StripIn | undefined = sent()[0];
            expect(turned?.pages.map((p) => p.rotation)).toEqual([0, 180, 90, 90, 0, 0, 0]);
            expect(turned?.copies).toEqual([{ id: 10 }, { id: 11 }, { id: 12 }]);
            expect(pageButton(panel, 3).find("img").attributes("style")).toContain("rotate(90deg)");

            window.dispatchEvent(new KeyboardEvent("keydown", { key: "z", metaKey: true }));
            await flushPromises();

            expect(sent()[1]?.pages.map((p) => p.rotation)).toEqual([0, 180, 0, 0, 0, 0, 0]);
            expect(panel.get("[data-strip-undo]").attributes("disabled")).toBeDefined();
        });

        it("cuts a copy with the scissors, keeping set-aside pages in their place", async () => {
            answerAsSent();
            const panel = await mountPanel(MESSY);

            const scissors = panel.get(`#scan-copy-11 [data-cut]`); // before page 4
            await scissors.trigger("click");
            await flushPromises();

            expect(sent()[0]).toEqual({
                copies: [{ id: 10 }, { id: 11 }, { id: null }, { id: 12 }],
                pages: [
                    { id: 1, rotation: 0, copy_index: 0 },
                    { id: 2, rotation: 180, copy_index: 0 },
                    { id: 3, rotation: 0, copy_index: 1 },
                    { id: 4, rotation: 0, copy_index: 2 },
                    { id: 5, rotation: 0, copy_index: 2 },
                    { id: 6, rotation: 0, copy_index: null },
                    { id: 7, rotation: 0, copy_index: 3 },
                ],
                delete_grades: false,
            });
            expect(panel.findAll("[data-copy]")).toHaveLength(4);
        });

        it("marks graded copies, and asks before a change deletes their grades", async () => {
            const graded: Scans = {
                ...MESSY,
                copies: MESSY.copies.map((c) => ({ ...c, graded: c.id === 11 })),
            };
            answerAsSent(graded);
            const panel = await mountPanel(graded);
            expect(panel.findAll("#scan-copy-11 [data-graded]")).toHaveLength(1);
            expect(panel.findAll("#scan-copy-10 [data-graded]")).toHaveLength(0);

            // Kept: the strip stays as it was.
            vi.mocked(arrangeStrip).mockRejectedValueOnce(new ApiError("copies_graded", [11]));
            confirm.mockResolvedValueOnce(false);
            await panel.get(`#scan-copy-11 [data-cut]`).trigger("click");
            await flushPromises();
            expect(confirm.mock.calls[0]?.[0].title).toBe("Delete the AI grades of copy 2?");
            expect(sent().map((strip) => strip.delete_grades)).toEqual([false]);
            expect(panel.findAll("[data-copy]")).toHaveLength(3);

            // Deleted: sent again, saying so.
            vi.mocked(arrangeStrip).mockRejectedValueOnce(new ApiError("copies_graded", [11]));
            confirm.mockResolvedValueOnce(true);
            await panel.get(`#scan-copy-11 [data-cut]`).trigger("click");
            await flushPromises();
            expect(sent().map((strip) => strip.delete_grades)).toEqual([false, false, true]);
            expect(panel.findAll("[data-copy]")).toHaveLength(4);
        });

        it("takes its keys anywhere on the page: Backspace sets aside, R turns", async () => {
            answerAsSent();
            const panel = await mountPanel(MESSY);

            await pageButton(panel, 5).trigger("click");
            (document.activeElement as HTMLElement | null)?.blur(); // e.g. after a toolbar click
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "Backspace" }));
            await flushPromises();
            expect(sent()[0]?.pages.find((p) => p.id === 5)?.copy_index).toBeNull();

            window.dispatchEvent(new KeyboardEvent("keydown", { key: "r" }));
            await flushPromises();
            expect(sent()[1]?.pages.find((p) => p.id === 5)?.rotation).toBe(90);
        });

        it("says what a cut or a join would do, and shows it from the toolbar", async () => {
            const panel = await mountPanel(MESSY);

            expect(panel.get("#scan-copy-11 [data-cut]").attributes("title")).toBe(
                "Pages 2–3 of copy 2 become a new copy",
            );
            expect(panel.get("#scan-copy-12 [data-join]").attributes("title")).toBe(
                "Copy 3 becomes part of copy 2 (4 pages together)",
            );

            await pageButton(panel, 4).trigger("click");
            const scissors = panel.get("#scan-copy-11 [data-cut] span");
            expect(scissors.classes()).toContain("opacity-0");
            await panel.get("[data-strip-action='cut']").trigger("mouseenter");
            expect(scissors.classes()).toContain("opacity-100");
            await panel.get("[data-strip-action='cut']").trigger("mouseleave");
            expect(scissors.classes()).toContain("opacity-0");

            // The button goes with the selection, without the mouse leaving it: so does its preview.
            await panel.get("[data-strip-action='cut']").trigger("mouseenter");
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
            await flushPromises();
            expect(panel.find("[data-strip-action='cut']").exists()).toBe(false);
            expect(scissors.classes()).toContain("opacity-0");
        });

        it("turns a page and sets it aside in the large view too", async () => {
            answerAsSent();
            const panel = await mountPanel(MESSY);

            await pageButton(panel, 3).trigger("dblclick");
            await flushPromises();
            expect(dialog()?.textContent).toContain("Copy 2 · Page 1 of 3");

            dialog()?.querySelector<HTMLElement>("[data-viewer-turn='90']")?.click();
            await flushPromises();
            expect(sent()[0]?.pages.find((p) => p.id === 3)?.rotation).toBe(90);

            dialog()?.querySelector<HTMLElement>("[data-viewer-aside]")?.click();
            await flushPromises();
            expect(sent()[1]?.pages.find((p) => p.id === 3)?.copy_index).toBeNull();
            expect(dialog()?.textContent).toContain("Bring back"); // the same page, now set aside

            document.dispatchEvent(new KeyboardEvent("keydown", { key: "z", metaKey: true }));
            await flushPromises();
            expect(sent()[2]?.pages.find((p) => p.id === 3)?.copy_index).toBe(1);
            expect(sent()).toHaveLength(3); // undone once, not by the strip as well
        });

        it("sets a page aside with the Delete key and joins copies with the link button", async () => {
            answerAsSent();
            const panel = await mountPanel(MESSY);

            await pageButton(panel, 5).trigger("click");
            await pageButton(panel, 5).trigger("keydown", { key: "Delete" });
            await flushPromises();
            expect(sent()[0]?.pages.find((p) => p.id === 5)?.copy_index).toBeNull();

            await panel.get("#scan-copy-12 [data-join]").trigger("click");
            await flushPromises();
            expect(sent()[1]?.copies).toEqual([{ id: 10 }, { id: 11 }]);
            expect(sent()[1]?.pages.find((p) => p.id === 7)?.copy_index).toBe(1);
        });

        it("offers to split the rest again after a change in a stack split by count", async () => {
            // 7 pages split by 2: copies 10 [1, 2], 11 [3, 4], 12 [5, 6], 13 [7].
            const byCount: Scans = {
                ...MESSY,
                uploads: [upload(1, { split_method: "page_count" })],
                copies: [
                    { id: 10, form_id: null, page_ids: [1, 2], graded: false, released: false },
                    { id: 11, form_id: null, page_ids: [3, 4], graded: false, released: false },
                    { id: 12, form_id: null, page_ids: [5, 6], graded: false, released: false },
                    { id: 13, form_id: null, page_ids: [7], graded: false, released: false },
                ],
                pages: [1, 2, 3, 4, 5, 6, 7].map((id) => page(id, 10 + Math.floor((id - 1) / 2))),
                warnings: [],
            };
            answerAsSent(byCount);
            const panel = await mountPanel(byCount);

            // Page 3 is a copy of its own (say, a student's single page): cut before page 4.
            await panel.get("#scan-copy-11 [data-cut]").trigger("click");
            await flushPromises();

            const offer = panel.get("[data-split-offer]");
            expect(offer.text()).toContain("Copy 2 changed");
            expect(offer.text()).toContain("stack.pdf");
            await offer.get("button").trigger("click"); // "Split again by 2 pages"
            await flushPromises();

            expect(sent()[1]).toEqual({
                copies: [{ id: 10 }, { id: 11 }, { id: 100 }, { id: 12 }],
                pages: [1, 2, 3, 4, 5, 6, 7].map((id) => ({
                    id,
                    rotation: 0,
                    copy_index: [0, 0, 1, 2, 2, 3, 3][id - 1],
                })),
                delete_grades: false,
            });
            expect(panel.find("[data-split-offer]").exists()).toBe(false);
        });

        it("can't be changed while the class or module is archived", async () => {
            const archived = {
                ...EXAM,
                course: {
                    ...EXAM.course,
                    module: { ...EXAM.course.module, archived_at: "2026-12-01T00:00:00Z" },
                },
            } as Exam;
            vi.mocked(fetchScans).mockResolvedValue(MESSY);
            wrapper = mount(
                defineComponent(() => () => h(UApp, () => h(ScansPanel, { exam: archived }))),
                { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
            );
            await flushPromises();

            expect(wrapper.find("[data-strip-toolbar]").exists()).toBe(false);
            expect(wrapper.find("[data-cut]").exists()).toBe(false);
            expect(wrapper.get("[data-page='1']").attributes("draggable")).toBe("false");
        });
    });
});
