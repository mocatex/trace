/**
 * Numbers and dates as people read them. Pages use these through `useFormat()`, which
 * passes the date style chosen in Settings and the interface language.
 */

/** "numeric": 15.12.2026 · "monthName": 15 Dec 2026 (German: 15. Dez. 2026). */
export type DateStyle = "numeric" | "monthName";

function intlLocale(locale: string): string {
    return locale === "de" ? "de-CH" : "en-GB";
}

function pad(n: number): string {
    return String(n).padStart(2, "0");
}

function showDate(date: Date, style: DateStyle, locale: string): string {
    if (style === "monthName") {
        return date.toLocaleDateString(intlLocale(locale), {
            day: "numeric",
            month: "short",
            year: "numeric",
        });
    }
    return `${pad(date.getDate())}.${pad(date.getMonth() + 1)}.${String(date.getFullYear())}`;
}

/** A calendar date as the API sends it ("2026-12-15"). Read as a local date on purpose:
 * `new Date("2026-12-15")` means midnight UTC, which is the day before west of UTC. */
export function formatDate(isoDate: string, style: DateStyle, locale: string): string {
    const [year = 1970, month = 1, day = 1] = isoDate.split("-").map(Number);
    return showDate(new Date(year, month - 1, day), style, locale);
}

/** The local day of a moment the API sends (e.g. when a class was archived,
 * "2026-12-01T23:30:00Z"): the 2nd in Switzerland, where it was already the 2nd. */
export function formatDay(timestamp: string, style: DateStyle, locale: string): string {
    return showDate(new Date(timestamp), style, locale);
}

/** Points with at most two decimals: 15, 10.5, 4.25. */
export function formatPoints(points: number, locale: string): string {
    return new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits: 2 }).format(points);
}

/** Today as the API expects a date: "2026-12-22" (local, not UTC). */
export function todayIso(): string {
    const now = new Date();
    return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
