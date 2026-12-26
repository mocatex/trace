import { describe, expect, it } from "vitest";

import { at, dayChoices, endAfter, nextDay, planOf } from "./schedule";

describe("schedule", () => {
    it("suggests today while the time is still ahead, else tomorrow", () => {
        expect(nextDay("02:00", new Date(2026, 11, 27, 1, 30))).toBe("2026-12-27");
        expect(nextDay("02:00", new Date(2026, 11, 27, 14, 0))).toBe("2026-12-28");
        expect(nextDay("02:00", new Date(2026, 11, 31, 23, 0))).toBe("2027-01-01");
    });

    it("ends at the first such time after the start: the same night or the next morning", () => {
        const late: Date = at("2026-12-27", "22:00");
        expect(endAfter(late, "06:00")).toEqual(new Date(2026, 11, 28, 6, 0));
        const night: Date = at("2026-12-28", "02:00");
        expect(endAfter(night, "06:00")).toEqual(new Date(2026, 11, 28, 6, 0));
        expect(endAfter(night, "02:00")).toEqual(new Date(2026, 11, 29, 2, 0)); // a full day
    });

    it("offers today and the next six days, also across a month", () => {
        expect(dayChoices(new Date(2026, 11, 29, 15, 0))).toEqual([
            "2026-12-29",
            "2026-12-30",
            "2026-12-31",
            "2027-01-01",
            "2027-01-02",
            "2027-01-03",
            "2027-01-04",
        ]);
    });

    it("turns a day and times into moments", () => {
        expect(planOf("2026-12-28", "02:00", null)).toEqual({
            start: new Date(2026, 11, 28, 2, 0),
            end: null,
        });
        expect(planOf("2026-12-28", "22:30", "06:00").end).toEqual(new Date(2026, 11, 29, 6, 0));
    });
});
