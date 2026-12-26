/**
 * When a run starts and pauses by itself (spec §4.5): a day, a start time and an optional end
 * time, all in local time. The end is the first such time after the start, so "22:00 to 06:00"
 * ends the next morning without asking for a second day.
 */

/** "02:00": hours and minutes, 24-hour clock. */
export type ClockTime = string;

/** The times a schedule suggests: the last ones used, at first the next 02:00 without an end. */
export interface ScheduleTimes {
    start: ClockTime;
    end: ClockTime | null;
}

export const FIRST_TIMES: ScheduleTimes = { start: "02:00", end: null };

/** How many days ahead a run can be scheduled: today and the next six. */
export const DAYS_AHEAD = 7;

/** A day as the date picker keeps it: "2026-12-28" (local). */
export type Day = string;

function pad(n: number): string {
    return String(n).padStart(2, "0");
}

export function dayOf(date: Date): Day {
    return `${String(date.getFullYear())}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function clockTimeOf(date: Date): ClockTime {
    return `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** That day at that time, local. */
export function at(day: Day, time: ClockTime): Date {
    const [year = 1970, month = 1, date = 1] = day.split("-").map(Number);
    const [hours = 0, minutes = 0] = time.split(":").map(Number);
    return new Date(year, month - 1, date, hours, minutes);
}

/** Today and the following days, for the day picker. */
export function dayChoices(now: Date, count: number = DAYS_AHEAD): Day[] {
    return Array.from({ length: count }, (_, i) => {
        const day = new Date(now.getFullYear(), now.getMonth(), now.getDate() + i);
        return dayOf(day);
    });
}

/** The day of the next `time` from now: today while it's still ahead, else tomorrow. */
export function nextDay(time: ClockTime, now: Date): Day {
    const today: Day = dayOf(now);
    if (at(today, time) > now) {
        return today;
    }
    return dayOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1));
}

/** The first moment at `time` after `start` (the same day, or the next). */
export function endAfter(start: Date, time: ClockTime): Date {
    const sameDay: Date = at(dayOf(start), time);
    if (sameDay > start) {
        return sameDay;
    }
    return at(dayOf(new Date(start.getFullYear(), start.getMonth(), start.getDate() + 1)), time);
}

/** What a run is given: its start and end as the API takes them. */
export interface Schedule {
    start_at: string;
    end_at: string | null;
}

export interface Plan {
    start: Date;
    end: Date | null;
}

export function planOf(day: Day, start: ClockTime, end: ClockTime | null): Plan {
    const begin: Date = at(day, start);
    return { start: begin, end: end === null ? null : endAfter(begin, end) };
}
