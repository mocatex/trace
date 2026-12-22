import { describe, expect, it, vi } from "vitest";

import { formatDate, formatDay, formatPoints, todayIso } from "./format";

describe("format", () => {
    it("shows dates as day.month.year in every language", () => {
        expect(formatDate("2026-10-20", "numeric", "en")).toBe("20.10.2026");
        expect(formatDate("2027-01-05", "numeric", "de")).toBe("05.01.2027");
    });

    it("shows dates with the month's name in the interface language", () => {
        expect(formatDate("2026-12-15", "monthName", "en")).toBe("15 Dec 2026");
        expect(formatDate("2026-12-15", "monthName", "de")).toBe("15. Dez. 2026");
    });

    it("shows a moment as its local day", () => {
        const moment = new Date(2026, 11, 2, 0, 30); // just after midnight, local time
        expect(formatDay(moment.toISOString(), "numeric", "en")).toBe("02.12.2026");
        expect(formatDay(moment.toISOString(), "monthName", "en")).toBe("2 Dec 2026");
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
