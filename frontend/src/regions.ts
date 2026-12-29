/**
 * The rules of the region editor that need no page: rectangles while drawing, moving and
 * resizing (fractions of the page as shown, from its top left), the colors of the exercises,
 * what the menu after drawing suggests, "One page per exercise", and Undo.
 */
import type { ExerciseSummary } from "@/api/exams";
import type { Region, RegionInput, RegionKind } from "@/api/regions";
import type { ScanCopy, ScanPage } from "@/api/scans";
import { A4 } from "@/scans";

export interface Rect {
    x: number;
    y: number;
    width: number;
    height: number;
}

export interface Point {
    x: number;
    y: number;
}

/** The smallest region: 1% of the page's side (2–3 mm). A shorter drag is a click. */
export const MIN_SIZE = 0.01;

/** Edges are kept to 5 decimals (a fiftieth of a pixel), so equal regions compare equal. */
const DECIMALS = 1e5;

function clamp(value: number, low: number, high: number): number {
    return Math.min(Math.max(value, low), high);
}

function round(value: number): number {
    return Math.round(value * DECIMALS) / DECIMALS;
}

/** Rounded by its edges, so it never ends past the page by rounding. (The difference of two
 * rounded edges is rounded already; rounding it again only drops the float noise.) */
function fromEdges(left: number, top: number, right: number, bottom: number): Rect {
    const x: number = round(left);
    const y: number = round(top);
    return { x, y, width: round(round(right) - x), height: round(round(bottom) - y) };
}

/** The rectangle between the two corners of a drag, cut to the page. */
export function rectBetween(a: Point, b: Point): Rect {
    return fromEdges(
        clamp(Math.min(a.x, b.x), 0, 1),
        clamp(Math.min(a.y, b.y), 0, 1),
        clamp(Math.max(a.x, b.x), 0, 1),
        clamp(Math.max(a.y, b.y), 0, 1),
    );
}

/** Big enough for a region; a smaller drag counts as a click. */
export function bigEnough(rect: Rect): boolean {
    return rect.width >= MIN_SIZE && rect.height >= MIN_SIZE;
}

/** Moved by (dx, dy), and kept whole on the page. */
export function moved(rect: Rect, dx: number, dy: number): Rect {
    const left: number = clamp(rect.x + dx, 0, 1 - rect.width);
    const top: number = clamp(rect.y + dy, 0, 1 - rect.height);
    return fromEdges(left, top, left + rect.width, top + rect.height);
}

/** The handles of a selected region: its sides and corners, by compass direction. */
export type Handle = "n" | "ne" | "e" | "se" | "s" | "sw" | "w" | "nw";
export const HANDLES: readonly Handle[] = ["n", "ne", "e", "se", "s", "sw", "w", "nw"];

/** Resized by dragging `handle` to `to`: the other sides stay. Never smaller than MIN_SIZE,
 * never past the page; dragged past the other side, it stops there. */
export function resized(rect: Rect, handle: Handle, to: Point): Rect {
    let left: number = rect.x;
    let top: number = rect.y;
    let right: number = rect.x + rect.width;
    let bottom: number = rect.y + rect.height;
    const x: number = clamp(to.x, 0, 1);
    const y: number = clamp(to.y, 0, 1);
    if (handle.includes("w")) {
        left = Math.min(x, right - MIN_SIZE);
    }
    if (handle.includes("e")) {
        right = Math.max(x, left + MIN_SIZE);
    }
    if (handle.includes("n")) {
        top = Math.min(y, bottom - MIN_SIZE);
    }
    if (handle.includes("s")) {
        bottom = Math.max(y, top + MIN_SIZE);
    }
    return fromEdges(left, top, right, bottom);
}

export function sameRect(a: Rect, b: Rect): boolean {
    return a.x === b.x && a.y === b.y && a.width === b.width && a.height === b.height;
}

/**
 * The size of a page shown as large as `height` allows (a CSS length), at most as wide as its
 * column: an explicit width, and the height from the page's shape. (Sizing the box by its
 * content instead, Safari takes the picture's own width of 1654 px, so regions placed in
 * fractions of the box end up too wide.)
 */
export function pageFit(ratio: number, height: string): Record<string, string> {
    return { width: `min(100%, calc((${height}) * ${String(ratio)}))`, aspectRatio: String(ratio) };
}

/** The margin added around a region when it's cut, as fractions of the page as shown. */
export function marginOf(page: Pick<ScanPage, "width" | "height" | "rotation">, pixels: number) {
    const width: number = page.width ?? A4.width;
    const height: number = page.height ?? A4.height;
    const sideways: boolean = page.rotation === 90 || page.rotation === 270;
    return {
        x: pixels / (sideways ? height : width),
        y: pixels / (sideways ? width : height),
    };
}

/** How many items each key has (items whose key is null don't count), e.g. regions per page. */
export function countBy<T, K>(items: Iterable<T>, key: (item: T) => K | null): Map<K, number> {
    const counts = new Map<K, number>();
    for (const item of items) {
        const k: K | null = key(item);
        if (k !== null) {
            counts.set(k, (counts.get(k) ?? 0) + 1);
        }
    }
    return counts;
}

/** Each answer region's part number and how many parts its answer has, in the order the AI
 * reads them (page by page, top to bottom, left to right), as the backend numbers them. */
export function answerParts(
    regions: readonly EditRegion[],
): Map<EditRegion, { part: number; total: number }> {
    const byExercise = new Map<number, EditRegion[]>();
    for (const region of regions) {
        if (region.exercise_id !== null) {
            byExercise.set(region.exercise_id, [
                ...(byExercise.get(region.exercise_id) ?? []),
                region,
            ]);
        }
    }
    const parts = new Map<EditRegion, { part: number; total: number }>();
    for (const list of byExercise.values()) {
        list.sort((a, b) => a.page - b.page || a.y - b.y || a.x - b.x);
        list.forEach((region, index) => {
            parts.set(region, { part: index + 1, total: list.length });
        });
    }
    return parts;
}

/** Where the menu after drawing goes (CSS for a box inside the page, 16rem wide): below the
 * region if there's room, else above it; over a region that fills most of the page, inside
 * its top. Never past the page's sides. */
export function menuPlacement(rect: Rect): Record<string, string> {
    const style: Record<string, string> = {
        left: `clamp(0px, ${String(rect.x * 100)}%, calc(100% - 16rem))`,
    };
    const bottom: number = rect.y + rect.height;
    if (bottom <= 0.65) {
        style.top = `calc(${String(bottom * 100)}% + 0.5rem)`;
    } else if (rect.y >= 0.35) {
        style.bottom = `calc(${String((1 - rect.y) * 100)}% + 0.5rem)`;
    } else {
        style.top = `calc(${String(rect.y * 100)}% + 1.75rem)`;
    }
    return style;
}

// ---- Exercises and their colors ----

/** One color per exercise, by its place in the form; strong enough on white paper. */
export const EXERCISE_COLORS: readonly string[] = [
    "#0284c7", // sky
    "#7c3aed", // violet
    "#d97706", // amber
    "#e11d48", // rose
    "#0d9488", // teal
    "#c026d3", // fuchsia
    "#65a30d", // lime
    "#ea580c", // orange
    "#4f46e5", // indigo
    "#0891b2", // cyan
];
export const MASK_COLOR = "#171717";
/** The name box: hidden from the AI like a mask, but lighter, so the name under it shows. */
export const NAME_COLOR = "#475569";

export function exerciseColor(index: number): string {
    return EXERCISE_COLORS[index % EXERCISE_COLORS.length] ?? MASK_COLOR;
}

/** What a region is for: an exercise's answer, a mask, or the name box (one per form). */
export type Target = { kind: "answer"; exerciseId: number } | { kind: "mask" } | { kind: "name" };

export function targetOf(region: Pick<EditRegion, "kind" | "exercise_id">): Target {
    if (region.kind === "answer" && region.exercise_id !== null) {
        return { kind: "answer", exerciseId: region.exercise_id };
    }
    return region.kind === "name" ? { kind: "name" } : { kind: "mask" };
}

export function sameTarget(a: Target, b: Target): boolean {
    return a.kind === "answer"
        ? b.kind === "answer" && a.exerciseId === b.exerciseId
        : a.kind === b.kind;
}

/** The fields of a region for a target. */
export function fieldsOf(target: Target): { kind: RegionKind; exercise_id: number | null } {
    return target.kind === "answer"
        ? { kind: "answer", exercise_id: target.exerciseId }
        : { kind: target.kind, exercise_id: null };
}

/**
 * The regions with the name box drawn at `drawn`: a form has one, so drawing it again moves
 * it (it keeps its id). In "only this copy" `replaces` is the template's name box: the copy's
 * own name box replaces it for that copy.
 */
export function placeNameBox(
    regions: readonly EditRegion[],
    drawn: Rect & { page: number },
    replaces: number | null,
): EditRegion[] {
    const old: EditRegion | undefined = regions.find((r) => r.kind === "name");
    const placed: EditRegion = {
        id: old?.id ?? null,
        replaces_id: replaces,
        kind: "name",
        exercise_id: null,
        page: drawn.page,
        x: drawn.x,
        y: drawn.y,
        width: drawn.width,
        height: drawn.height,
    };
    return old === undefined ? [...regions, placed] : regions.map((r) => (r === old ? placed : r));
}

/** The region `id` becomes the name box; the one that was the name box before becomes a mask,
 * so what it covered stays hidden from the AI. */
export function asNameBox(regions: readonly EditRegion[], id: number): EditRegion[] {
    return regions.map((r) => {
        if (r.id === id) {
            return { ...r, kind: "name", exercise_id: null };
        }
        return r.kind === "name" ? { ...r, kind: "mask" } : r;
    });
}

/** What the menu after drawing suggests: the target picked in the list; without one, the
 * first exercise that has no region yet; when all have one, the first exercise. */
export function suggestedTarget(
    picked: Target | null,
    exercises: readonly Pick<ExerciseSummary, "id">[],
    regions: readonly Pick<EditRegion, "exercise_id">[],
): Target {
    if (picked) {
        return picked;
    }
    const drawn = new Set<number | null>(regions.map((r) => r.exercise_id));
    const next = exercises.find((exercise) => !drawn.has(exercise.id)) ?? exercises[0];
    return next ? { kind: "answer", exerciseId: next.id } : { kind: "mask" };
}

// ---- "One page per exercise" ----

/** Where "One page per exercise" puts the first exercise: page 1 when a copy has as many pages
 * as the form has exercises, page 2 when it has one more (a cover page); null otherwise. */
export function onePageStart(exercises: number, pagesPerCopy: number | null): number | null {
    if (exercises === 0 || pagesPerCopy === null) {
        return null;
    }
    if (pagesPerCopy === exercises) {
        return 1;
    }
    return pagesPerCopy === exercises + 1 ? 2 : null;
}

/** Every exercise gets its whole page, in order. The masks and the name box stay; the answer
 * regions drawn before are replaced. null when the pages don't fit (onePageStart). */
export function onePagePerExercise(
    exercises: readonly Pick<ExerciseSummary, "id">[],
    pagesPerCopy: number | null,
    regions: readonly EditRegion[],
): EditRegion[] | null {
    const start: number | null = onePageStart(exercises.length, pagesPerCopy);
    if (start === null) {
        return null;
    }
    return [
        ...regions.filter((region) => region.kind !== "answer"),
        ...exercises.map((exercise, index) => ({
            id: null,
            replaces_id: null,
            kind: "answer" as const,
            exercise_id: exercise.id,
            page: start + index,
            x: 0,
            y: 0,
            width: 1,
            height: 1,
        })),
    ];
}

// ---- Taking over another variant's regions ----

/**
 * The regions of another variant, for one that has none yet: each answer region goes to the
 * exercise with the same label, the masks and the name box come along. Left out: exercises this
 * variant doesn't have, and pages its copies don't have. null when nothing fits.
 */
export function takenOver(
    source: readonly EditRegion[],
    from: readonly Pick<ExerciseSummary, "id" | "label">[],
    to: readonly Pick<ExerciseSummary, "id" | "label">[],
    pages: number,
): EditRegion[] | null {
    const labels = new Map(from.map((exercise) => [exercise.id, exercise.label]));
    const ids = new Map(to.map((exercise) => [exercise.label, exercise.id]));
    const taken: EditRegion[] = source.flatMap((region) => {
        if (region.page > pages) {
            return [];
        }
        if (region.exercise_id === null) {
            return [{ ...region, id: null }];
        }
        const id: number | undefined = ids.get(labels.get(region.exercise_id) ?? "");
        return id === undefined ? [] : [{ ...region, id: null, exercise_id: id }];
    });
    return taken.length > 0 ? taken : null;
}

// ---- Saving and Undo ----

/** A region as the editor works with it: every field there, `id` null for a new one. */
export type EditRegion = Required<RegionInput>;

export function toInput(region: Region | RegionInput): EditRegion {
    return {
        id: region.id ?? null,
        replaces_id: region.replaces_id ?? null,
        kind: region.kind,
        exercise_id: region.exercise_id ?? null,
        page: region.page,
        x: region.x,
        y: region.y,
        width: region.width,
        height: region.height,
    };
}

export function sameRegions(a: readonly RegionInput[], b: readonly RegionInput[]): boolean {
    return JSON.stringify(a.map(toInput)) === JSON.stringify(b.map(toInput));
}

/** The regions from before a change, to send again for Undo: one deleted since then comes
 * back as a new region, because its id is gone. */
export function restorable(
    regions: readonly EditRegion[],
    stored: ReadonlySet<number>,
): EditRegion[] {
    return regions.map((region) =>
        region.id !== null && stored.has(region.id) ? region : { ...region, id: null },
    );
}

// ---- One copy's own regions ----

export interface Applying {
    region: EditRegion;
    /** A copy's own region ("only this copy"). */
    own: boolean;
}

/** The regions that apply to one copy: the template's, except those its own regions replace,
 * then its own (replacements and extra regions). */
export function applyingRegions(
    template: readonly EditRegion[],
    own: readonly EditRegion[],
): Applying[] {
    const replaced = new Set<number | null>(own.map((region) => region.replaces_id));
    return [
        ...template
            .filter((region) => region.id === null || !replaced.has(region.id))
            .map((region) => ({ region, own: false })),
        ...own.map((region) => ({ region, own: true })),
    ];
}

/** A copy's own regions after a template region was moved or resized for it alone: a
 * replacement with the same exercise; null if one already exists (it is changed instead). */
export function withReplacement(
    own: readonly EditRegion[],
    template: EditRegion,
    rect: Rect,
): EditRegion[] | null {
    if (template.id === null || own.some((region) => region.replaces_id === template.id)) {
        return null;
    }
    return [...own, { ...template, id: null, replaces_id: template.id, ...rect }];
}

// ---- Which copy is shown ----

export interface CopyChoice {
    copy: ScanCopy;
    /** Its number in the exam (1, 2, …), as on the Scans step. */
    number: number;
    /** False: its variant isn't known yet (a mixed stack, until the Students step). */
    known: boolean;
}

/** The copies a form's regions can be drawn on: its own copies, then those whose variant
 * isn't known yet. */
export function copiesOfForm(copies: readonly ScanCopy[], formId: number): CopyChoice[] {
    const numbered: CopyChoice[] = copies.map((copy, index) => ({
        copy,
        number: index + 1,
        known: copy.form_id !== null,
    }));
    return [
        ...numbered.filter((choice) => choice.copy.form_id === formId),
        ...numbered.filter((choice) => choice.copy.form_id === null),
    ];
}

/** The copy shown first: the first with the printed number of pages, else the first. */
export function firstCopy(
    choices: readonly CopyChoice[],
    pagesPerCopy: number | null,
): CopyChoice | undefined {
    return choices.find((choice) => choice.copy.page_ids.length === pagesPerCopy) ?? choices[0];
}
