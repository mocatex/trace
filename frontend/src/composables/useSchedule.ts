import { useOverlay } from "@nuxt/ui/composables";
import { useLocalStorage } from "@vueuse/core";

import ScheduleModal from "@/components/ScheduleModal.vue";
import { clockTimeOf, FIRST_TIMES, type Schedule, type ScheduleTimes } from "@/schedule";

/** The times used last, remembered in this browser: the next schedule suggests them. */
export const lastTimes = useLocalStorage<ScheduleTimes>("trace-schedule", FIRST_TIMES);

export interface ScheduleOptions {
    title: string;
    confirmLabel: string;
    /** A scheduled run's own times, when changing them. */
    current?: { start_at: string | null; end_at: string | null };
}

/** Ask when a run starts and whether it pauses by itself: `await schedule({ … })` gives the
 * moments, or undefined when the dialog is closed. */
export function useSchedule(): (options: ScheduleOptions) => Promise<Schedule | undefined> {
    const overlay = useOverlay();
    return async (options: ScheduleOptions): Promise<Schedule | undefined> => {
        const own = options.current;
        const modal = overlay.create(ScheduleModal, { destroyOnClose: true });
        const result = (await modal.open({
            title: options.title,
            confirmLabel: options.confirmLabel,
            start: own?.start_at ? new Date(own.start_at) : null,
            startTime: lastTimes.value.start,
            endTime: own
                ? own.end_at
                    ? clockTimeOf(new Date(own.end_at))
                    : null
                : lastTimes.value.end,
        }).result) as Schedule | undefined;
        if (result) {
            lastTimes.value = {
                start: clockTimeOf(new Date(result.start_at)),
                end: result.end_at ? clockTimeOf(new Date(result.end_at)) : null,
            };
        }
        return result;
    };
}
