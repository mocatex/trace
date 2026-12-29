import { describe, expect, it } from "vitest";

import type { ScanCopy, ScanPage, ScanUpload } from "@/api/scans";

import {
    cutPreview,
    isPdf,
    joinPreview,
    pageLook,
    partlyGraded,
    processingJobs,
    shownRatio,
    stripGroups,
    suggestedKind,
} from "./scans";

function page(id: number, copyId: number | null, extra: Partial<ScanPage> = {}): ScanPage {
    return {
        id,
        upload_id: 1,
        copy_id: copyId,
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

function copy(id: number, pageIds: number[]): ScanCopy {
    return { id, form_id: null, page_ids: pageIds, graded: false, released: false };
}

function aside(id: number, extra: Partial<ScanPage> = {}): ScanPage {
    return page(id, null, { empty: true, set_aside: true, ...extra });
}

/** Each run as "copy number: places", e.g. "1: 1 2 –" (– a set-aside page). */
function runs(pages: ScanPage[], copies: ScanCopy[]): string[] {
    return stripGroups(pages, copies).map(
        (group) =>
            `${group.number === null ? "aside" : String(group.number)}: ${group.pages
                .map((item) => (item.place === null ? "–" : String(item.place)))
                .join(" ")}`,
    );
}

describe("stripGroups", () => {
    it("makes one run per copy, numbered in strip order", () => {
        const pages = [page(1, 10), page(2, 10), page(3, 11), page(4, 11)];
        expect(runs(pages, [copy(10, [1, 2]), copy(11, [3, 4])])).toEqual(["1: 1 2", "2: 1 2"]);
    });

    it("puts the empty backs of a duplex scan into the run before them, without a place", () => {
        const pages = [page(1, 10), aside(2), page(3, 10), aside(4), page(5, 11), aside(6)];
        const groups = stripGroups(pages, [copy(10, [1, 3]), copy(11, [5])]);
        expect(runs(pages, [copy(10, [1, 3]), copy(11, [5])])).toEqual(["1: 1 – 2 –", "2: 1 –"]);
        expect(groups.map((g) => g.counted)).toEqual([2, 1]); // set-aside pages don't count
    });

    it("gives set-aside pages at the start of an upload a run of their own", () => {
        const pages = [
            page(1, 10),
            aside(2, { upload_id: 2 }), // the first page of the next PDF is empty
            page(3, 11, { upload_id: 2 }),
        ];
        expect(runs(pages, [copy(10, [1]), copy(11, [3])])).toEqual(["1: 1", "aside: –", "2: 1"]);
    });

    it("starts a new run where a new upload starts, also for the same copy id", () => {
        const pages = [page(1, 10), page(2, 10, { upload_id: 2 })];
        const groups = stripGroups(pages, [copy(10, [1, 2])]);
        expect(groups).toHaveLength(2);
        expect(new Set(groups.map((g) => g.key)).size).toBe(2); // keys stay unique
    });

    it("counts a copy in two runs as one: its pages numbered on, its total in both", () => {
        // A student's extra sheet, uploaded on its own (upload 2), joined to their copy 11.
        const pages = [page(1, 10), page(2, 10), page(3, 11), page(4, 11, { upload_id: 2 })];
        const copies = [copy(10, [1, 2]), copy(11, [3, 4])];
        expect(runs(pages, copies)).toEqual(["1: 1 2", "2: 1", "2: 2"]);
        const groups = stripGroups(pages, copies);
        expect(groups.map((g) => g.counted)).toEqual([2, 2, 2]);
        expect(joinPreview(groups, 4)).toEqual({ number: 2, pages: 4 }); // copy 2 counted once
        expect(cutPreview(groups, 4)).toMatchObject({ number: 2, from: 2, to: 2 });
    });

    it("returns nothing for no pages", () => {
        expect(stripGroups([], [])).toEqual([]);
    });
});

describe("what a cut or a join would do", () => {
    // Copy 1: pages 1–3 (and an empty back), copy 2: pages 5–6.
    const pages = [page(1, 10), page(2, 10), page(3, 10), aside(4), page(5, 11), page(6, 11)];
    const groups = stripGroups(pages, [copy(10, [1, 2, 3]), copy(11, [5, 6])]);

    it("cuts from a page to the end of its copy", () => {
        expect(cutPreview(groups, 2)).toMatchObject({ number: 1, from: 2, to: 3 });
        expect(cutPreview(groups, 1)).toBeNull(); // the copy's first page
        expect(cutPreview(groups, 4)).toBeNull(); // set aside
    });

    it("joins a copy with the one before, counting both copies' pages", () => {
        expect(joinPreview(groups, 6)).toEqual({ number: 2, pages: 5 });
        expect(joinPreview(groups, 2)).toBeNull(); // the first copy
        expect(joinPreview(groups, 4)).toBeNull(); // set aside
    });
});

describe("pageLook", () => {
    it("shows an upright page as it is and turns an upside-down one in place", () => {
        expect(pageLook(page(1, null))).toEqual({
            aspectRatio: "1655 / 2339",
            imageStyle: { width: "100%", height: "100%", transform: "none" },
        });
        expect(pageLook(page(1, null, { rotation: 180 })).imageStyle.transform).toBe(
            "rotate(180deg)",
        );
    });

    it("lays a page turned by 90° on its side and sizes the image to fill the box", () => {
        const look = pageLook({ width: 200, height: 400, rotation: 90 });
        expect(look.aspectRatio).toBe("400 / 200");
        expect(look.imageStyle).toMatchObject({
            width: "50%",
            height: "200%",
            transform: "translate(-50%, -50%) rotate(90deg)",
        });
        expect(shownRatio({ width: 200, height: 400, rotation: 270 })).toBe(2);
    });

    it("assumes A4 upright while the size isn't known yet", () => {
        expect(shownRatio({ width: null, height: null, rotation: 0 })).toBeCloseTo(210 / 297);
    });
});

function upload(id: number, job: number | null, status: ScanUpload["status"]): ScanUpload {
    return { id, job_id: job, status } as ScanUpload;
}

describe("uploading", () => {
    it("takes PDFs by type or by name", () => {
        expect(isPdf(new File(["x"], "stack.pdf", { type: "application/pdf" }))).toBe(true);
        expect(isPdf(new File(["x"], "STACK.PDF"))).toBe(true);
        expect(isPdf(new File(["x"], "scan.jpg", { type: "image/jpeg" }))).toBe(false);
    });

    it("suggests a class stack for one file and one PDF per student for several", () => {
        const file = new File(["x"], "a.pdf");
        expect(suggestedKind([file])).toBe("stack");
        expect(suggestedKind([file, file])).toBe("per_student");
        expect(suggestedKind([])).toBe("stack");
    });

    it("groups the uploads still being prepared by their job", () => {
        const jobs = processingJobs([
            upload(1, 5, "ready"),
            upload(2, 6, "processing"),
            upload(3, 6, "processing"),
            upload(4, 7, "processing"),
            upload(5, null, "processing"),
        ]);
        expect(jobs.map((job) => [job.jobId, job.uploads.map((u) => u.id)])).toEqual([
            [6, [2, 3]],
            [7, [4]],
        ]);
    });
});

describe("partlyGraded", () => {
    const graded = { graded: true };
    const open = { graded: false, released: false };

    it("is only true while some copies are graded and others aren't", () => {
        expect(partlyGraded([graded, open])).toBe(true);
        expect(partlyGraded([graded, graded])).toBe(false);
        expect(partlyGraded([open])).toBe(false);
        expect(partlyGraded([])).toBe(false);
    });
});
