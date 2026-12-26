/**
 * Changing the page strip by hand (M3 step 5): turn, cut, join, move, set aside, bring back,
 * and split the rest of a stack again by the page count.
 *
 * Every change takes the strip as stored and gives the whole new strip, which the Scans step
 * sends (`toStripIn`); Undo sends the strip from before. A copy is an object here, compared
 * by identity, so a copy cut off another needs no id until the backend gives it one.
 */
import type { Scans, StripIn } from "@/api/scans";

export type Rotation = 0 | 90 | 180 | 270;

/** A copy while the strip is changed: `id` null for a new one. */
export interface StripCopy {
    readonly id: number | null;
}

export interface StripItem {
    readonly id: number;
    readonly uploadId: number;
    readonly rotation: Rotation;
    /** null: set aside. */
    readonly copy: StripCopy | null;
}

/** Every page of the prepared uploads, in strip order. */
export type EditStrip = readonly StripItem[];

/** A change: the new strip, and the copy it fixed (for "split the rest again"), if any. */
export interface StripChange {
    strip: EditStrip;
    /** A page of the copy the teacher just fixed; null when no copy was fixed (turning). */
    anchor: number | null;
}

export type Side = "before" | "after";

function rotation(degrees: number): Rotation {
    const turned: number = ((degrees % 360) + 360) % 360;
    return turned === 90 || turned === 180 || turned === 270 ? turned : 0;
}

/** The strip as stored: the pages of prepared uploads (the backend's strip), in order. */
export function stripFrom(scans: Scans): EditStrip {
    const ready = new Set<number>(
        scans.uploads.filter((u) => u.status === "ready").map((u) => u.id),
    );
    const copies = new Map<number, StripCopy>();
    return scans.pages
        .filter((page) => ready.has(page.upload_id))
        .map((page) => {
            let copy: StripCopy | null = null;
            if (page.copy_id !== null) {
                copy = copies.get(page.copy_id) ?? { id: page.copy_id };
                copies.set(page.copy_id, copy);
            }
            return {
                id: page.id,
                uploadId: page.upload_id,
                rotation: rotation(page.rotation),
                copy,
            };
        });
}

/** What the backend gets: the copies in order of their first page, every page in order. */
export function toStripIn(strip: EditStrip): StripIn {
    const index = new Map<StripCopy, number>();
    for (const item of strip) {
        if (item.copy && !index.has(item.copy)) {
            index.set(item.copy, index.size);
        }
    }
    return {
        copies: [...index.keys()].map((copy) => ({ id: copy.id })),
        pages: strip.map((item) => ({
            id: item.id,
            rotation: item.rotation,
            copy_index: item.copy ? (index.get(item.copy) ?? null) : null,
        })),
        delete_grades: false,
    };
}

export function sameStrip(a: StripIn, b: StripIn): boolean {
    return JSON.stringify(a) === JSON.stringify(b);
}

/** The last page of `copy` (that counts), for "split the rest again" after it. */
function lastPageOf(strip: EditStrip, copy: StripCopy | null): number | null {
    return strip.findLast((item) => copy !== null && item.copy === copy)?.id ?? null;
}

function changed(strip: EditStrip, fixed: StripCopy | null): StripChange {
    return { strip, anchor: lastPageOf(strip, fixed) };
}

/**
 * The copy a page at `index` belongs to when it counts again: the one of the nearest page
 * before it that counts, if from the same upload; else the one of the nearest after it. Only
 * set-aside pages lie in between, so that copy stays in one piece.
 */
function copyAround(strip: EditStrip, index: number, uploadId: number): StripCopy | null {
    const before: StripItem | undefined = strip.slice(0, index).findLast((item) => item.copy);
    if (before?.copy && before.uploadId === uploadId) {
        return before.copy;
    }
    const after: StripItem | undefined = strip.slice(index + 1).find((item) => item.copy);
    return after?.copy && after.uploadId === uploadId ? after.copy : null;
}

// ---- The changes ----

/** Turn pages clockwise by `degrees` (90, 180, 270; -90 turns left). */
export function turn(strip: EditStrip, ids: ReadonlySet<number>, degrees: number): StripChange {
    return {
        strip: strip.map((item) =>
            ids.has(item.id) ? { ...item, rotation: rotation(item.rotation + degrees) } : item,
        ),
        anchor: null,
    };
}

/** "New copy from this page": the page and the rest of its copy become a new copy. */
export function cutBefore(strip: EditStrip, pageId: number): StripChange | null {
    const at: number = strip.findIndex((item) => item.id === pageId);
    const copy: StripCopy | null = strip[at]?.copy ?? null;
    if (copy === null || !strip.slice(0, at).some((item) => item.copy === copy)) {
        return null; // set aside, or the copy's first page already
    }
    const fresh: StripCopy = { id: null };
    return changed(
        strip.map((item, index) =>
            index >= at && item.copy === copy ? { ...item, copy: fresh } : item,
        ),
        copy,
    );
}

/** "Join with the copy before": the page's copy becomes part of the copy before it. */
export function joinWithPrevious(strip: EditStrip, pageId: number): StripChange | null {
    const copy: StripCopy | null = strip.find((item) => item.id === pageId)?.copy ?? null;
    const first: number = strip.findIndex((item) => copy !== null && item.copy === copy);
    const previous: StripCopy | null =
        strip.slice(0, Math.max(first, 0)).findLast((item) => item.copy)?.copy ?? null;
    if (copy === null || previous === null) {
        return null;
    }
    return changed(
        strip.map((item) => (item.copy === copy ? { ...item, copy: previous } : item)),
        previous,
    );
}

/** The pages stay in their place but count for no copy; a copy left without pages goes. */
export function setAside(strip: EditStrip, ids: ReadonlySet<number>): StripChange | null {
    const fixed: StripCopy | null =
        strip.find((item) => ids.has(item.id) && item.copy)?.copy ?? null;
    if (fixed === null) {
        return null; // all set aside already
    }
    return changed(
        strip.map((item) => (ids.has(item.id) ? { ...item, copy: null } : item)),
        fixed,
    );
}

/** Set-aside pages count again, in the copy around them (or a new copy if there is none). */
export function bringBack(strip: EditStrip, ids: ReadonlySet<number>): StripChange | null {
    const next: StripItem[] = [...strip];
    let fresh: StripCopy | undefined;
    let fixed: StripCopy | undefined;
    for (const [index, item] of next.entries()) {
        if (ids.has(item.id) && !item.copy) {
            const copy: StripCopy =
                copyAround(next, index, item.uploadId) ?? (fresh ??= { id: null });
            next[index] = { ...item, copy };
            fixed ??= copy;
        }
    }
    return fixed === undefined ? null : changed(next, fixed);
}

/**
 * Move pages (dragged) before or after `targetId`. Pages that count join the copy there:
 * the target's, or for a set-aside target the copy around it. Set-aside pages stay so.
 */
export function move(
    strip: EditStrip,
    ids: ReadonlySet<number>,
    targetId: number,
    side: Side,
): StripChange | null {
    if (ids.has(targetId)) {
        return null;
    }
    const rest: StripItem[] = strip.filter((item) => !ids.has(item.id));
    const at: number = rest.findIndex((item) => item.id === targetId);
    const target: StripItem | undefined = rest[at];
    if (target === undefined) {
        return null;
    }
    const fresh: StripCopy = { id: null };
    const copy: StripCopy = target.copy ?? copyAround(rest, at, target.uploadId) ?? fresh;
    const moving: StripItem[] = strip
        .filter((item) => ids.has(item.id))
        .map((item) => (item.copy ? { ...item, copy } : item));
    const place: number = side === "before" ? at : at + 1;
    const next: StripItem[] = [...rest.slice(0, place), ...moving, ...rest.slice(place)];
    return sameStrip(toStripIn(next), toStripIn(strip)) ? null : changed(next, copy);
}

/**
 * "Split the rest again by the page count": the pages of the stack after the copy of
 * `anchor` become copies of `perCopy` pages each (the last may have fewer), as TRACE split
 * them by count. Set-aside pages stay so; copies wholly in that part keep their ids.
 */
export function splitRest(strip: EditStrip, anchor: number, perCopy: number): StripChange | null {
    const anchorCopy: StripCopy | null = strip.find((item) => item.id === anchor)?.copy ?? null;
    const last: number = strip.findLastIndex(
        (item) => anchorCopy !== null && item.copy === anchorCopy,
    );
    const uploadId: number | undefined = strip[last]?.uploadId;
    const end: number = strip.findLastIndex((item) => item.uploadId === uploadId);
    if (anchorCopy === null || perCopy < 1 || end <= last) {
        return null;
    }
    const part: EditStrip = strip.slice(last + 1, end + 1);
    const outside = new Set<StripCopy | null>(
        [...strip.slice(0, last + 1), ...strip.slice(end + 1)].map((item) => item.copy),
    );
    const ids: number[] = [
        ...new Set(part.map((item) => item.copy).filter((c) => c !== null && !outside.has(c))),
    ].flatMap((copy) => (copy?.id == null ? [] : [copy.id]));
    let counted = 0;
    let copy: StripCopy = { id: null };
    const split: StripItem[] = part.map((item) => {
        if (item.copy === null) {
            return item;
        }
        if (counted % perCopy === 0) {
            copy = { id: ids[counted / perCopy] ?? null };
        }
        counted += 1;
        return { ...item, copy };
    });
    const next: StripItem[] = [...strip.slice(0, last + 1), ...split, ...strip.slice(end + 1)];
    return sameStrip(toStripIn(next), toStripIn(strip)) ? null : changed(next, anchorCopy);
}
