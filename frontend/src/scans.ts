/**
 * The rules of the Scans step that need no page: which files can be uploaded, how the page
 * strip is cut into copies, and how a turned page is drawn.
 */
import type { ScanCopy, ScanPage, ScanUpload, UploadKind } from "@/api/scans";

// ---- Uploading ----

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

// ---- The page strip ----

export interface StripPage {
    page: ScanPage;
    /** Its place in its copy (1, 2, …); null: set aside, it doesn't count. */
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
    /** Its pages that count, i.e. not set aside. */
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
                counted: 0,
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
        const counts: boolean = copy !== undefined && !page.set_aside;
        if (counts) {
            current.counted += 1;
        }
        current.pages.push({ page, place: counts ? current.counted : null });
    }
    return groups;
}

// ---- Drawing a page ----

/** A4 upright, for a page whose size isn't known yet. */
const A4 = { width: 210, height: 297 };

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
