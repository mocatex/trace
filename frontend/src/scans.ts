/**
 * The rules of the Scans step that need no page: which files can be uploaded, how the page
 * strip is cut into copies, and how a turned page is drawn.
 */
import type { ScanCopy, ScanPage, ScanUpload, UploadKind } from "@/api/scans";

// ---- Uploading ----

/** The most pages one copy may have (the backend's MAX_PAGES_PER_COPY, domain/scans.py). */
export const MAX_PAGES_PER_COPY = 50;

/** A valid number of pages per copy: a whole number from 1 to MAX_PAGES_PER_COPY. */
export function validPagesPerCopy(value: number | null): value is number {
    return value !== null && Number.isInteger(value) && value >= 1 && value <= MAX_PAGES_PER_COPY;
}

/** PDFs by type, or by name: some systems drop files without a type. */
export function isPdf(file: File): boolean {
    return file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
}

/** One file: most likely a class stack; several: most likely one PDF per student. */
export function suggestedKind(files: readonly File[]): UploadKind {
    return files.length > 1 ? "per_student" : "stack";
}

/** Uploads whose pages are still being prepared, by the job that prepares them (one job per
 * upload request), oldest first. */
export function processingJobs(
    uploads: readonly ScanUpload[],
): { jobId: number; uploads: ScanUpload[] }[] {
    const jobs = new Map<number, ScanUpload[]>();
    for (const upload of uploads) {
        if (upload.status === "processing" && upload.job_id !== null) {
            jobs.set(upload.job_id, [...(jobs.get(upload.job_id) ?? []), upload]);
        }
    }
    return [...jobs].map(([jobId, list]) => ({ jobId, uploads: list }));
}

/** Some copies are graded and others aren't (e.g. after a late scan): only then is it worth
 * saying which. */
export function partlyGraded(copies: readonly { graded: boolean }[]): boolean {
    return copies.some((c) => c.graded) && copies.some((c) => !c.graded);
}

// ---- The page strip ----

export interface StripPage {
    page: ScanPage;
    /** Its place in its copy (1, 2, …), counted on in a later run of the same copy; null: set
     * aside, it doesn't count. */
    place: number | null;
}

/** A run of pages in the strip: one copy, with the set-aside pages that lie after its pages. */
export interface StripGroup {
    /** Unique in the strip (a copy edited by hand may later come in two runs). */
    key: string;
    /** null: set-aside pages at the start of an upload, before any copy. */
    copy: ScanCopy | null;
    /** The copy's number in the exam (1, 2, …), by its first page. */
    number: number | null;
    pages: StripPage[];
    /** How many pages of the copy count (not set aside), in all its runs: a copy joined
     * with a page of another upload comes in two runs, with the same count. 0 without a copy. */
    counted: number;
}

/**
 * The strip's runs, from the pages in strip order. A set-aside page (e.g. the empty back of a
 * duplex scan) joins the run before it, if that run is of the same upload; at the start of an
 * upload it starts a run of its own.
 */
export function stripGroups(pages: readonly ScanPage[], copies: readonly ScanCopy[]): StripGroup[] {
    const numbers = new Map<number, { copy: ScanCopy; number: number }>(
        copies.map((copy, index) => [copy.id, { copy, number: index + 1 }]),
    );
    const totals = new Map<number, number>();
    for (const page of pages) {
        if (page.copy_id !== null && !page.set_aside && numbers.has(page.copy_id)) {
            totals.set(page.copy_id, (totals.get(page.copy_id) ?? 0) + 1);
        }
    }
    const placed = new Map<number, number>();
    const groups: StripGroup[] = [];
    let current: StripGroup | undefined;
    let currentUpload: number | undefined;
    for (const page of pages) {
        const copy = page.copy_id === null ? undefined : numbers.get(page.copy_id);
        const sameUpload: boolean = currentUpload === page.upload_id;
        if (copy && (current?.copy?.id !== copy.copy.id || !sameUpload)) {
            current = {
                key: `copy-${String(copy.copy.id)}-${String(groups.length)}`,
                copy: copy.copy,
                number: copy.number,
                pages: [],
                counted: totals.get(copy.copy.id) ?? 0,
            };
            groups.push(current);
        } else if (!copy && (!current || !sameUpload)) {
            current = {
                key: `aside-${String(page.id)}`,
                copy: null,
                number: null,
                pages: [],
                counted: 0,
            };
            groups.push(current);
        }
        if (!current) {
            continue; // not reached: every branch above leaves a run
        }
        currentUpload = page.upload_id;
        let place: number | null = null;
        if (copy !== undefined && !page.set_aside) {
            place = (placed.get(copy.copy.id) ?? 0) + 1;
            placed.set(copy.copy.id, place);
        }
        current.pages.push({ page, place });
    }
    return groups;
}

/** A cut or a join about to happen, to show in the strip: the page the action is for. */
export interface StripPreview {
    kind: "cut" | "join";
    pageId: number;
}

/** What "New copy from this page" would do: pages `from`–`to` of copy `number` become a copy
 * of their own. Null where it can't cut (set aside, or the copy's first page). */
export function cutPreview(
    groups: readonly StripGroup[],
    pageId: number,
): { key: string; number: number; from: number; to: number } | null {
    for (const group of groups) {
        const place: number | null | undefined = group.pages.find(
            (i) => i.page.id === pageId,
        )?.place;
        if (place !== undefined) {
            return group.number !== null && place !== null && place > 1
                ? { key: group.key, number: group.number, from: place, to: group.counted }
                : null;
        }
    }
    return null;
}

/** What "Join with the copy before" would do: copy `number` becomes part of copy `number - 1`,
 * `pages` pages together. Null for the first copy or a set-aside page. */
export function joinPreview(
    groups: readonly StripGroup[],
    pageId: number,
): { number: number; pages: number } | null {
    const group: StripGroup | undefined = groups.find((g) =>
        g.pages.some((item) => item.page.id === pageId && item.place !== null),
    );
    const number: number | null = group?.number ?? null;
    if (number === null || number < 2) {
        return null;
    }
    // Each copy counted once, also if it comes in several runs.
    const counts = new Map<number | null, number>(groups.map((g) => [g.number, g.counted]));
    return { number, pages: (counts.get(number) ?? 0) + (counts.get(number - 1) ?? 0) };
}

// ---- Drawing a page ----

/** A4 upright, for a page whose size isn't known yet. */
/** The shape of a page not rendered yet. */
export const A4 = { width: 210, height: 297 };

export interface PageLook {
    /** The CSS aspect ratio of the page as it's shown (turned). */
    aspectRatio: string;
    /** For the image inside a box of that ratio: turned, and for 90° and 270° resized so the
     * turned image fills the box. */
    imageStyle: Record<string, string>;
}

type Drawn = Pick<ScanPage, "width" | "height" | "rotation">;

function sideways(page: Drawn): boolean {
    return page.rotation === 90 || page.rotation === 270;
}

/** The page's width ÷ height as it's shown: turned by 90° or 270° it's lying on its side. */
export function shownRatio(page: Drawn): number {
    const width: number = page.width ?? A4.width;
    const height: number = page.height ?? A4.height;
    return sideways(page) ? height / width : width / height;
}

/** The image is stored as scanned; its `rotation` is applied when it's shown. */
export function pageLook(page: Drawn): PageLook {
    const width: number = page.width ?? A4.width;
    const height: number = page.height ?? A4.height;
    if (sideways(page)) {
        return {
            aspectRatio: `${String(height)} / ${String(width)}`,
            imageStyle: {
                position: "absolute",
                left: "50%",
                top: "50%",
                width: `${String((width / height) * 100)}%`,
                height: `${String((height / width) * 100)}%`,
                transform: `translate(-50%, -50%) rotate(${String(page.rotation)}deg)`,
            },
        };
    }
    return {
        aspectRatio: `${String(width)} / ${String(height)}`,
        imageStyle: {
            width: "100%",
            height: "100%",
            transform: page.rotation === 180 ? "rotate(180deg)" : "none",
        },
    };
}
