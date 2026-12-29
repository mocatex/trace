import { describe, expect, it } from "vitest";

import type { ScanCopy } from "@/api/scans";

import {
    answerParts,
    applyingRegions,
    asNameBox,
    bigEnough,
    copiesOfForm,
    countBy,
    exerciseColor,
    EXERCISE_COLORS,
    firstCopy,
    marginOf,
    menuPlacement,
    MIN_SIZE,
    moved,
    onePagePerExercise,
    onePageStart,
    pageFit,
    placeNameBox,
    rectBetween,
    resized,
    restorable,
    sameRegions,
    sameTarget,
    suggestedTarget,
    takenOver,
    targetOf,
    toInput,
    withReplacement,
    type EditRegion,
} from "./regions";

function region(fields: Partial<EditRegion> = {}): EditRegion {
    return {
        id: 1,
        replaces_id: null,
        kind: "answer",
        exercise_id: 10,
        page: 1,
        x: 0.1,
        y: 0.2,
        width: 0.5,
        height: 0.3,
        ...fields,
    };
}

function copy(id: number, formId: number | null, pages: number): ScanCopy {
    return {
        id,
        form_id: formId,
        page_ids: Array.from({ length: pages }, (_, i) => id * 10 + i),
        graded: false,
        released: false,
    };
}

describe("drawing, moving and resizing", () => {
    it("draws from any corner, cut to the page", () => {
        expect(rectBetween({ x: 0.6, y: 0.5 }, { x: 0.2, y: 0.1 })).toEqual({
            x: 0.2,
            y: 0.1,
            width: 0.4,
            height: 0.4,
        });
        const outside = rectBetween({ x: -0.2, y: 0.9 }, { x: 0.3, y: 1.4 });
        expect(outside.x).toBe(0);
        expect(outside.y).toBe(0.9);
        expect(outside.x + outside.width).toBeCloseTo(0.3, 9);
        expect(outside.y + outside.height).toBeLessThanOrEqual(1);
    });

    it("keeps edges to 5 decimals and never past the page by rounding", () => {
        const rect = rectBetween({ x: 0.333_337, y: 0.2 }, { x: 1, y: 0.4 });
        expect(rect.x).toBe(0.333_34);
        expect(rect.x + rect.width).toBeLessThanOrEqual(1 + 1e-12);
    });

    it("counts a tiny drag as a click", () => {
        expect(bigEnough({ x: 0.1, y: 0.1, width: MIN_SIZE, height: MIN_SIZE })).toBe(true);
        expect(bigEnough({ x: 0.1, y: 0.1, width: 0.5, height: MIN_SIZE / 2 })).toBe(false);
    });

    it("moves a region and keeps it whole on the page", () => {
        const rect = { x: 0.1, y: 0.2, width: 0.5, height: 0.3 };
        const right = moved(rect, 0.1, -0.05);
        expect(right.x).toBeCloseTo(0.2, 9);
        expect(right.y).toBeCloseTo(0.15, 9);
        expect(right.width).toBeCloseTo(0.5, 9);
        expect(moved(rect, 0.9, 0.9)).toEqual({ x: 0.5, y: 0.7, width: 0.5, height: 0.3 });
        expect(moved(rect, -1, -1)).toEqual({ x: 0, y: 0, width: 0.5, height: 0.3 });
    });

    it("resizes by a corner or a side; the other sides stay", () => {
        const rect = { x: 0.2, y: 0.2, width: 0.4, height: 0.4 };
        const corner = resized(rect, "se", { x: 0.7, y: 0.9 });
        expect([corner.x, corner.y]).toEqual([0.2, 0.2]);
        expect(corner.width).toBeCloseTo(0.5, 9);
        expect(corner.height).toBeCloseTo(0.7, 9);
        const top = resized(rect, "n", { x: 0.9, y: 0.1 });
        expect([top.x, top.y, top.width]).toEqual([0.2, 0.1, 0.4]);
        expect(top.height).toBeCloseTo(0.5, 9);
    });

    it("stops a handle dragged past the other side, and at the page's edge", () => {
        const rect = { x: 0.2, y: 0.2, width: 0.4, height: 0.4 };
        const crossed = resized(rect, "w", { x: 0.9, y: 0.5 });
        expect(crossed.x + crossed.width).toBeCloseTo(0.6, 9);
        expect(crossed.width).toBeCloseTo(MIN_SIZE, 9);
        const outside = resized(rect, "nw", { x: -0.5, y: -0.5 });
        expect([outside.x, outside.y]).toEqual([0, 0]);
    });

    it("sizes a page by an explicit width, never wider than its column", () => {
        expect(pageFit(0.7, "max(30rem, 100dvh - 12rem)")).toEqual({
            width: "min(100%, calc((max(30rem, 100dvh - 12rem)) * 0.7))",
            aspectRatio: "0.7",
        });
    });

    it("turns the margin into fractions of the page as shown", () => {
        const page = { width: 1654, height: 2339, rotation: 0 as const };
        expect(marginOf(page, 39)).toEqual({ x: 39 / 1654, y: 39 / 2339 });
        expect(marginOf({ ...page, rotation: 90 }, 39)).toEqual({ x: 39 / 2339, y: 39 / 1654 });
    });
});

describe("what a region is for", () => {
    const exercises = [{ id: 10 }, { id: 11 }, { id: 12 }];

    it("suggests the picked target, else the first exercise without a region", () => {
        expect(suggestedTarget({ kind: "mask" }, exercises, [])).toEqual({ kind: "mask" });
        expect(suggestedTarget(null, exercises, [region({ exercise_id: 10 })])).toEqual({
            kind: "answer",
            exerciseId: 11,
        });
        const all = exercises.map((e) => region({ exercise_id: e.id }));
        expect(suggestedTarget(null, exercises, all)).toEqual({ kind: "answer", exerciseId: 10 });
        expect(suggestedTarget(null, [], [])).toEqual({ kind: "mask" });
    });

    it("gives every exercise a color, round and round", () => {
        expect(exerciseColor(0)).toBe(EXERCISE_COLORS[0]);
        expect(exerciseColor(EXERCISE_COLORS.length + 1)).toBe(EXERCISE_COLORS[1]);
    });
});

describe("one page per exercise", () => {
    const exercises = [{ id: 10 }, { id: 11 }];

    it("starts on page 1, or on page 2 after a cover page; otherwise it can't", () => {
        expect(onePageStart(2, 2)).toBe(1);
        expect(onePageStart(2, 3)).toBe(2);
        expect(onePageStart(2, 4)).toBeNull();
        expect(onePageStart(3, 2)).toBeNull();
        expect(onePageStart(0, 1)).toBeNull();
        expect(onePageStart(2, null)).toBeNull();
    });

    it("gives each exercise its whole page, keeps the masks and replaces answer regions", () => {
        const mask = region({ id: 5, kind: "mask", exercise_id: null });
        const result = onePagePerExercise(exercises, 3, [mask, region({ id: 6 })]);
        expect(result).toEqual([
            mask,
            { ...region({ id: null, exercise_id: 10, page: 2 }), x: 0, y: 0, width: 1, height: 1 },
            { ...region({ id: null, exercise_id: 11, page: 3 }), x: 0, y: 0, width: 1, height: 1 },
        ]);
        expect(onePagePerExercise(exercises, 5, [mask])).toBeNull();
    });
});

describe("saving and Undo", () => {
    it("compares regions field by field, a new one's missing fields as null", () => {
        expect(sameRegions([region()], [toInput({ ...region() })])).toBe(true);
        expect(sameRegions([region()], [region({ x: 0.2 })])).toBe(false);
        expect(toInput({ kind: "mask", page: 1, x: 0, y: 0, width: 1, height: 1 })).toEqual({
            id: null,
            replaces_id: null,
            kind: "mask",
            exercise_id: null,
            page: 1,
            x: 0,
            y: 0,
            width: 1,
            height: 1,
        });
    });

    it("brings a region deleted since then back as a new one", () => {
        const before = [region({ id: 1 }), region({ id: 2, y: 0.6 })];
        expect(restorable(before, new Set([1]))).toEqual([
            region({ id: 1 }),
            region({ id: null, y: 0.6 }),
        ]);
    });
});

describe("one copy's own regions", () => {
    const template = [region({ id: 1 }), region({ id: 2, kind: "mask", exercise_id: null })];

    it("replaces the template's regions it has its own for, and adds the others", () => {
        const replacement = region({ id: 7, replaces_id: 1, y: 0.25 });
        const extra = region({ id: 8, page: 4 });
        expect(applyingRegions(template, [replacement, extra])).toEqual([
            { region: template[1], own: false },
            { region: replacement, own: true },
            { region: extra, own: true },
        ]);
        expect(applyingRegions(template, []).every((a) => !a.own)).toBe(true);
    });

    it("moves a template region for one copy as a replacement with the same exercise", () => {
        const rect = { x: 0.1, y: 0.3, width: 0.5, height: 0.3 };
        expect(withReplacement([], region({ id: 1 }), rect)).toEqual([
            region({ id: null, replaces_id: 1, ...rect }),
        ]);
        // Replaced already (its replacement is changed instead), or not saved yet.
        expect(
            withReplacement([region({ id: 7, replaces_id: 1 })], region({ id: 1 }), rect),
        ).toBeNull();
        expect(withReplacement([], region({ id: null }), rect)).toBeNull();
    });
});

describe("which copy is shown", () => {
    it("lists the form's copies, then those whose variant isn't known yet", () => {
        const copies = [copy(1, 7, 3), copy(2, 8, 3), copy(3, null, 3), copy(4, 7, 4)];
        expect(copiesOfForm(copies, 7).map((c) => [c.copy.id, c.number, c.known])).toEqual([
            [1, 1, true],
            [4, 4, true],
            [3, 3, false],
        ]);
    });

    it("shows first a copy with the printed number of pages", () => {
        const choices = copiesOfForm([copy(1, 7, 4), copy(2, 7, 3)], 7);
        expect(firstCopy(choices, 3)?.copy.id).toBe(2);
        expect(firstCopy(choices, 5)?.copy.id).toBe(1);
        expect(firstCopy([], 3)).toBeUndefined();
    });
});

describe("counting and numbering regions", () => {
    it("counts by a key, leaving out items without one", () => {
        const regions: EditRegion[] = [
            region({ page: 1 }),
            region({ page: 2, kind: "mask", exercise_id: null }),
            region({ page: 1 }),
        ];

        expect(countBy(regions, (r) => r.page)).toEqual(
            new Map([
                [1, 2],
                [2, 1],
            ]),
        );
        expect(countBy(regions, (r) => r.exercise_id)).toEqual(new Map([[10, 2]]));
    });

    it("numbers an answer's parts in reading order: page, then top to bottom, left to right", () => {
        const lower: EditRegion = region({ id: 1, y: 0.6 });
        const nextPage: EditRegion = region({ id: 2, page: 2, y: 0.1 });
        const right: EditRegion = region({ id: 3, x: 0.6, y: 0.2 });
        const left: EditRegion = region({ id: 4, x: 0.1, y: 0.2 });
        const alone: EditRegion = region({ id: 5, exercise_id: 11 });
        const mask: EditRegion = region({ id: 6, kind: "mask", exercise_id: null });

        const parts = answerParts([lower, nextPage, right, left, alone, mask]);

        expect([left, right, lower, nextPage].map((r) => parts.get(r))).toEqual(
            [1, 2, 3, 4].map((part) => ({ part, total: 4 })),
        );
        expect(parts.get(alone)).toEqual({ part: 1, total: 1 });
        expect(parts.has(mask)).toBe(false);
    });
});

describe("menuPlacement", () => {
    it("puts the menu below a region, above one low on the page, inside one filling it", () => {
        expect(menuPlacement({ x: 0.25, y: 0.25, width: 0.5, height: 0.25 })).toEqual({
            left: "clamp(0px, 25%, calc(100% - 16rem))",
            top: "calc(50% + 0.5rem)",
        });
        expect(menuPlacement({ x: 0, y: 0.75, width: 0.5, height: 0.125 }).bottom).toBe(
            "calc(25% + 0.5rem)",
        );
        expect(menuPlacement({ x: 0, y: 0, width: 1, height: 1 }).top).toBe("calc(0% + 1.75rem)");
    });
});

describe("the name box", () => {
    const answer: EditRegion = region({ id: 1 });
    const name: EditRegion = region({ id: 2, kind: "name", exercise_id: null, y: 0.05 });
    const drawn = { page: 1, x: 0.2, y: 0.02, width: 0.4, height: 0.05 };

    it("is a target of its own", () => {
        expect(targetOf(name)).toEqual({ kind: "name" });
        expect(sameTarget({ kind: "name" }, { kind: "mask" })).toBe(false);
        expect(sameTarget({ kind: "name" }, targetOf(name))).toBe(true);
    });

    it("moves when drawn again, keeping its id; the first one is added", () => {
        expect(placeNameBox([answer, name], drawn, null)).toEqual([
            answer,
            { ...drawn, id: 2, replaces_id: null, kind: "name", exercise_id: null },
        ]);
        expect(placeNameBox([answer], drawn, null).at(-1)).toMatchObject({
            id: null,
            kind: "name",
        });
    });

    it("in only this copy replaces the template's name box", () => {
        expect(placeNameBox([], drawn, 2)).toEqual([
            { ...drawn, id: null, replaces_id: 2, kind: "name", exercise_id: null },
        ]);
    });

    it("taken over by another region leaves the old one a mask, still hidden", () => {
        const mask: EditRegion = region({ id: 3, kind: "mask", exercise_id: null });
        expect(asNameBox([answer, name, mask], 3).map((r) => [r.id, r.kind])).toEqual([
            [1, "answer"],
            [2, "mask"],
            [3, "name"],
        ]);
    });

    it("stays when every exercise gets its whole page", () => {
        const placed = onePagePerExercise([{ id: 10 }], 1, [answer, name]);
        expect(placed?.map((r) => r.kind)).toEqual(["name", "answer"]);
    });
});

describe("takenOver", () => {
    const FROM = [
        { id: 10, label: "1" },
        { id: 11, label: "2" },
    ];

    it("matches the exercises by number, with the masks and the name box, all as new regions", () => {
        const source = [
            region(),
            region({ id: 2, exercise_id: 11 }),
            region({ id: 3, kind: "name", exercise_id: null }),
        ];
        const taken = takenOver(source, FROM, [{ id: 20, label: "1" }], 4);
        expect(taken?.map((r) => [r.id, r.kind, r.exercise_id])).toEqual([
            [null, "answer", 20], // exercise 2 isn't in this variant
            [null, "name", null],
        ]);
    });

    it("leaves out pages the copies don't have, and says when nothing fits", () => {
        const source = [region({ page: 3 })];
        expect(takenOver(source, FROM, FROM, 3)).toHaveLength(1);
        expect(takenOver(source, FROM, FROM, 2)).toBeNull();
    });
});
