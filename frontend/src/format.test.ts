import { describe, expect, it, vi } from "vitest";

import {
    formatDate,
    formatDay,
    formatMoment,
    formatPoints,
    parseDateText,
    parsePoints,
    pointsPlural,
    roundPoints,
    todayIso,
} from "./format";

describe("points", () => {
    it("rounds to two decimals without float noise", () => {
        expect(0.1 + 0.2).not.toBe(0.3);
        expect(roundPoints(0.1 + 0.2)).toBe(0.3);
        expect(roundPoints(4.255)).toBe(4.26);
    });

    it("picks the plural for 0, 1 and every other amount, halves included", () => {
        expect([0, 1, 0.5, 1.5, 2, 48].map(pointsPlural)).toEqual([0, 1, 2, 2, 2, 2]);
    });
});

describe("format", () => {
    it("shows dates as day.month.year in every language", () => {
        expect(formatDate("2026-10-20", "numeric", "en")).toBe("20.10.2026");
        expect(formatDate("2027-01-05", "numeric", "de")).toBe("05.01.2027");
    });

    it("shows dates with the month's name in the interface language", () => {
        expect(formatDate("2026-12-15", "monthName", "en")).toBe("15 Dec 2026");
        expect(formatDate("2026-12-15", "monthName", "de")).toBe("15. Dez. 2026");
    });

    it("shows a moment's time, with its date when it isn't today", () => {
        const now = new Date(2027, 0, 12, 22, 15);
        const tonight = new Date(2027, 0, 12, 23, 5).toISOString();
        const night = new Date(2027, 0, 13, 2, 0).toISOString();
        expect(formatMoment(tonight, "numeric", "de", now)).toBe("23:05");
        expect(formatMoment(night, "numeric", "de", now)).toBe("13.01.2027 02:00");
        expect(formatMoment(night, "monthName", "en", now)).toBe("13 Jan 2027 02:00");
    });

    it("shows a moment as its local day", () => {
        const moment = new Date(2026, 11, 2, 0, 30); // just after midnight, local time
        expect(formatDay(moment.toISOString(), "numeric", "en")).toBe("02.12.2026");
        expect(formatDay(moment.toISOString(), "monthName", "en")).toBe("2 Dec 2026");
    });

    it("reads typed points with a point or a comma", () => {
        expect(parsePoints("47.5")).toBe(47.5);
        expect(parsePoints(" 47,5 ")).toBe(47.5);
        expect(parsePoints("47,")).toBe(47); // halfway through typing "47,5"
        expect(parsePoints("4.25")).toBe(4.25);
        expect(parsePoints("")).toBeNull();
    });

    it("refuses what isn't points", () => {
        for (const text of ["4.555", "-1", "abc", "4.5.1", ",5", "1 000"]) {
            expect(parsePoints(text)).toBeUndefined();
        }
    });

    it("reads typed dates, day first", () => {
        expect(parseDateText("18.06.2024")).toBe("2024-06-18");
        expect(parseDateText(" 18.6.24 ")).toBe("2024-06-18");
        expect(parseDateText("1/2/2027")).toBe("2027-02-01");
        expect(parseDateText("29.2.2028")).toBe("2028-02-29"); // a leap year
    });

    it("refuses what isn't a date", () => {
        for (const text of [
            "",
            "18.06",
            "31.2.2027",
            "29.2.2027",
            "13.13.2027",
            "2027-01-05",
            "abc",
        ]) {
            expect(parseDateText(text)).toBeUndefined();
        }
    });

    it("shows points with at most two decimals and a decimal point", () => {
        expect(formatPoints(15, "de")).toBe("15");
        expect(formatPoints(10.5, "de")).toBe("10.5");
        expect(formatPoints(4.25, "en")).toBe("4.25");
    });

    it("gives today's local date", () => {
        vi.useFakeTimers();
        vi.setSystemTime(new Date(2027, 0, 5, 23, 30)); // late evening, local time
        expect(todayIso()).toBe("2027-01-05");
        vi.useRealTimers();
    });
});
