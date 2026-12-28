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

/** Two decimals at most, without the float noise of e.g. 0.1 + 0.2 (0.30000000000000004). */
export function roundPoints(value: number): number {
    return Math.round(value * 100) / 100;
}

/** The count that picks the right "no points | 1 point | 2 points" text in vue-i18n: 0, 1, or
 * 2 for every other amount, so 0.5 points are "points" too (0.5 itself would pick "point"). */
export function pointsPlural(points: number): number {
    return points === 0 || points === 1 ? points : 2;
}

/** A moment with its time: "14:30" today, "13.01.2027 02:00" on another day (local time). */
export function formatMoment(
    timestamp: string,
    style: DateStyle,
    locale: string,
    now: Date = new Date(),
): string {
    const date = new Date(timestamp);
    const time = `${pad(date.getHours())}:${pad(date.getMinutes())}`;
    return date.toDateString() === now.toDateString()
        ? time
        : `${showDate(date, style, locale)} ${time}`;
}

/** Points with at most two decimals: 15, 10.5, 4.25. */
export function formatPoints(points: number, locale: string): string {
    return new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits: 2 }).format(points);
}

/** A difference with its sign: +0.5, −1, 0. */
export function formatSigned(value: number, locale: string): string {
    return new Intl.NumberFormat(intlLocale(locale), {
        maximumFractionDigits: 2,
        signDisplay: "exceptZero",
    }).format(value);
}

/** A share from 0 to 1 as a whole percentage: 83 %. */
export function formatShare(share: number, locale: string): string {
    return new Intl.NumberFormat(intlLocale(locale), {
        style: "percent",
        maximumFractionDigits: 0,
    }).format(share);
}

/** mm² of ink written in an answer, with one decimal: 0.0, 1.3, 14.2. */
export function formatInk(mm2: number, locale: string): string {
    return new Intl.NumberFormat(intlLocale(locale), {
        minimumFractionDigits: 1,
        maximumFractionDigits: 1,
    }).format(mm2);
}

/** Typed points as a number, or null when the text is empty: "47.5" and "47,5" both give
 * 47.5. Undefined if it isn't one: letters, a minus sign, more than two decimals. */
export function parsePoints(text: string): number | null | undefined {
    const trimmed: string = text.trim();
    if (trimmed === "") {
        return null;
    }
    if (!/^\d+([.,]\d{0,2})?$/.test(trimmed)) {
        return undefined;
    }
    return Number(trimmed.replace(",", "."));
}

/** A typed date as the API expects it, or undefined if it isn't one: "18.6.2024",
 * "18.06.24" and "18/6/2024" all give "2024-06-18"; "31.2.2024" gives undefined.
 * Two-digit years are 20xx. */
export function parseDateText(text: string): string | undefined {
    const match = /^(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})$/.exec(text.trim());
    if (!match) {
        return undefined;
    }
    const [day, month, year] = match.slice(1).map(Number) as [number, number, number];
    const fullYear: number = year < 100 ? 2000 + year : year;
    const date = new Date(fullYear, month - 1, day);
    if (date.getDate() !== day || date.getMonth() !== month - 1) {
        return undefined; // e.g. 31.2.: Date would roll over into March
    }
    return `${String(fullYear)}-${pad(month)}-${pad(day)}`;
}

/** Today as the API expects a date: "2026-12-22" (local, not UTC). */
export function todayIso(): string {
    const now = new Date();
    return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}
