import { describe, expect, it } from "vitest";

import type { Scans } from "@/api/scans";
import {
    bringBack,
    cutBefore,
    joinWithPrevious,
    move,
    setAside,
    splitRest,
    stripFrom,
    toStripIn,
    turn,
    type EditStrip,
    type StripChange,
    type StripCopy,
    type StripItem,
} from "@/stripEdits";

/**
 * A strip from a short description: "10:1,2,3 _4 11:5,6,7" is copy 10 with pages 1–3, page 4
 * set aside, copy 11 with pages 5–7; "|" starts the next upload.
 */
function strip(text: string): EditStrip {
    const copies = new Map<string, StripCopy>();
    const items: StripItem[] = [];
    let uploadId = 1;
    for (const part of text.split(" ")) {
        if (part === "|") {
            uploadId += 1;
        } else if (part.startsWith("_")) {
            items.push({ id: Number(part.slice(1)), uploadId, rotation: 0, copy: null });
        } else {
            const [copyId = "", pages = ""] = part.split(":");
            const copy: StripCopy = copies.get(copyId) ?? { id: Number(copyId) };
            copies.set(copyId, copy);
            for (const id of pages.split(",")) {
                items.push({ id: Number(id), uploadId, rotation: 0, copy });
            }
        }
    }
    return items;
}

/** The strip described the same way back; a new copy shows as "new". */
function view(result: EditStrip | StripChange | null): string {
    const items: EditStrip = result === null ? [] : "strip" in result ? result.strip : result;
    const parts: string[] = [];
    let last: StripCopy | null = null;
    let uploadId: number | undefined;
    for (const item of items) {
        if (uploadId !== undefined && item.uploadId !== uploadId) {
            parts.push("|");
            last = null;
        }
        uploadId = item.uploadId;
        if (item.copy === null) {
            parts.push(`_${String(item.id)}`);
        } else if (item.copy === last) {
            parts.push(`${parts.pop() ?? ""},${String(item.id)}`);
        } else {
            parts.push(`${String(item.copy.id ?? "new")}:${String(item.id)}`);
        }
        last = item.copy; // a set-aside page ends the group
    }
    return parts.join(" ");
}

const STORED = "10:1,2,3 _4 11:5,6,7";

describe("stripFrom and toStripIn", () => {
    it("take the pages of prepared uploads in order, with their copies", () => {
        const scans = {
            uploads: [
                { id: 1, status: "ready" },
                { id: 2, status: "processing" },
            ],
            pages: [
                { id: 1, upload_id: 1, rotation: 0, copy_id: 10 },
                { id: 2, upload_id: 1, rotation: 180, copy_id: 10 },
                { id: 3, upload_id: 1, rotation: 0, copy_id: null },
                { id: 4, upload_id: 1, rotation: 0, copy_id: 11 },
                { id: 5, upload_id: 2, rotation: 0, copy_id: null },
            ],
        } as unknown as Scans;

        expect(toStripIn(stripFrom(scans))).toEqual({
            copies: [{ id: 10 }, { id: 11 }],
            pages: [
                { id: 1, rotation: 0, copy_index: 0 },
                { id: 2, rotation: 180, copy_index: 0 },
                { id: 3, rotation: 0, copy_index: null },
                { id: 4, rotation: 0, copy_index: 1 },
            ],
            delete_grades: false,
        });
    });
});

describe("turning", () => {
    it("turns the chosen pages, and fixes no copy", () => {
        const result: StripChange = turn(strip(STORED), new Set([2, 5]), -90);

        expect(result.strip.map((item) => item.rotation)).toEqual([0, 270, 0, 0, 270, 0, 0]);
        expect(turn(result.strip, new Set([2]), 180).strip[1]?.rotation).toBe(90);
        expect(result.anchor).toBeNull();
    });
});

describe("cutting and joining", () => {
    it("starts a new copy at a page; the copy before it is the one fixed", () => {
        const result = cutBefore(strip(STORED), 2);

        expect(view(result)).toBe("10:1 new:2,3 _4 11:5,6,7");
        expect(result?.anchor).toBe(1);
        expect(toStripIn(result?.strip ?? []).copies).toEqual([
            { id: 10 },
            { id: null },
            { id: 11 },
        ]);
    });

    it("can't cut before a copy's first page or a set-aside page", () => {
        expect(cutBefore(strip(STORED), 1)).toBeNull();
        expect(cutBefore(strip(STORED), 4)).toBeNull();
    });

    it("joins a copy with the copy before it, across set-aside pages", () => {
        const result = joinWithPrevious(strip(STORED), 6);

        expect(view(result)).toBe("10:1,2,3 _4 10:5,6,7");
        expect(toStripIn(result?.strip ?? []).copies).toEqual([{ id: 10 }]);
        expect(result?.anchor).toBe(7);
        expect(joinWithPrevious(strip(STORED), 2)).toBeNull(); // the first copy
    });
});

describe("setting aside and bringing back", () => {
    it("keeps a set-aside page in its place; a copy left without pages goes", () => {
        expect(view(setAside(strip(STORED), new Set([3])))).toBe("10:1,2 _3 _4 11:5,6,7");
        const emptied = setAside(strip("10:1 11:2,3"), new Set([1]));
        expect(toStripIn(emptied?.strip ?? []).copies).toEqual([{ id: 11 }]);
        expect(setAside(strip(STORED), new Set([4]))).toBeNull(); // nothing changes
    });

    it("brings a page back into the copy before it, or else the one after it", () => {
        expect(view(bringBack(strip(STORED), new Set([4])))).toBe("10:1,2,3,4 11:5,6,7");
        expect(view(bringBack(strip("_1 10:2,3"), new Set([1])))).toBe("10:1,2,3");
    });

    it("doesn't bring a page back into another upload's copy", () => {
        expect(view(bringBack(strip("10:1,2 | _3 11:4"), new Set([3])))).toBe("10:1,2 | 11:3,4");
        expect(view(bringBack(strip("10:1,2 | _3 _4"), new Set([3, 4])))).toBe("10:1,2 | new:3,4");
    });
});

describe("moving", () => {
    it("moves pages within their copy", () => {
        expect(view(move(strip(STORED), new Set([3]), 2, "before"))).toBe("10:1,3,2 _4 11:5,6,7");
    });

    it("moves pages into another copy, where they're dropped", () => {
        const result = move(strip(STORED), new Set([5]), 3, "after");

        expect(view(result)).toBe("10:1,2,3,5 _4 11:6,7");
        expect(result?.anchor).toBe(5);
        expect(view(move(strip(STORED), new Set([3]), 5, "before"))).toBe("10:1,2 _4 11:3,5,6,7");
    });

    it("dropped beside a set-aside page, they join the copy around it", () => {
        expect(view(move(strip(STORED), new Set([7]), 4, "after"))).toBe("10:1,2,3 _4 10:7 11:5,6");
    });

    it("keeps set-aside pages set aside, and ignores a drop on themselves", () => {
        expect(view(move(strip(STORED), new Set([4]), 7, "after"))).toBe("10:1,2,3 11:5,6,7 _4");
        expect(move(strip(STORED), new Set([2]), 2, "after")).toBeNull();
        expect(move(strip(STORED), new Set([2]), 1, "after")).toBeNull(); // the same place
    });
});

describe("splitting the rest again", () => {
    // One extra sheet in copy 11 (split by count), so copies 12 and 13 are shifted by one.
    const SHIFTED = "10:1,2,3 11:4,5,6 12:7,8,9 13:10,11";

    it("splits the stack's pages after the fixed copy by the page count", () => {
        const fixed = move(strip(SHIFTED), new Set([7]), 6, "after"); // copy 11 gets 4 pages

        expect(view(fixed)).toBe("10:1,2,3 11:4,5,6,7 12:8,9 13:10,11");
        const again = splitRest(fixed?.strip ?? [], fixed?.anchor ?? 0, 3);
        expect(view(again)).toBe("10:1,2,3 11:4,5,6,7 12:8,9,10 13:11");
    });

    it("leaves set-aside pages aside and other uploads alone", () => {
        const result = splitRest(strip("10:1,2 _3 11:4,5,6,7 | 20:8,9,10"), 1, 3);

        expect(view(result)).toBe("10:1,2 _3 11:4,5,6 new:7 | 20:8,9,10");
    });

    it("offers nothing when the split wouldn't change", () => {
        expect(splitRest(strip("10:1,2,3 11:4,5,6"), 1, 3)).toBeNull();
        expect(splitRest(strip("10:1,2,3 11:4,5,6"), 4, 3)).toBeNull(); // nothing after it
    });
});
