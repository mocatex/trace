import { useLocalStorage } from "@vueuse/core";
import { useI18n } from "vue-i18n";

import {
    formatDate,
    formatDay,
    formatInk,
    formatMoment,
    formatPoints,
    formatShare,
    formatSigned,
    type DateStyle,
} from "@/format";

/** The date style chosen in Settings, remembered in this browser like the language.
 * Independent of the language: "15.12.2026" in English is fine too. */
export const dateStyle = useLocalStorage<DateStyle>("trace-date-style", "numeric");

export interface Format {
    /** "2026-12-15" → "15.12.2026" or "15 Dec 2026". */
    date: (isoDate: string) => string;
    /** The local day of a moment, e.g. when a class was archived. */
    day: (timestamp: string) => string;
    /** A moment with its time: "14:30" today, "13.01.2027 02:00" otherwise. */
    moment: (timestamp: string) => string;
    /** 15, 10.5, 4.25. */
    points: (points: number) => string;
    /** mm² of ink in an answer: 0.0, 1.3. */
    ink: (mm2: number) => string;
    /** A difference with its sign: +0.5, −1, 0. */
    signed: (value: number) => string;
    /** A share from 0 to 1: 83 %. */
    share: (share: number) => string;
}

/** Dates and points the way this browser is set up (Settings). Used in templates, they
 * update by themselves when the date style or the language changes. */
export function useFormat(): Format {
    const { locale } = useI18n();
    return {
        date: (isoDate) => formatDate(isoDate, dateStyle.value, locale.value),
        day: (timestamp) => formatDay(timestamp, dateStyle.value, locale.value),
        moment: (timestamp) => formatMoment(timestamp, dateStyle.value, locale.value),
        points: (points) => formatPoints(points, locale.value),
        ink: (mm2) => formatInk(mm2, locale.value),
        signed: (value) => formatSigned(value, locale.value),
        share: (share) => formatShare(share, locale.value),
    };
}
