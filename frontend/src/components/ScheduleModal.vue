<script setup lang="ts">
import { Time } from "@internationalized/date";
/**
 * When a run starts, and whether it pauses by itself (spec §4.5): a day, a start time and an
 * optional end time, 24-hour clock. Opened through `useSchedule`, which waits for the answer
 * and remembers the times used last. Closes with the moments as ISO strings, or nothing.
 */
import type { SelectItem } from "@nuxt/ui";
import { useIntervalFn, useNow } from "@vueuse/core";
import { computed, ref, shallowRef } from "vue";
import { useI18n } from "vue-i18n";

import { useFormat } from "@/composables/useFormat";
import {
    clockTimeOf,
    dayChoices,
    dayOf,
    nextDay,
    planOf,
    type ClockTime,
    type Day,
    type Plan,
    type Schedule,
} from "@/schedule";

const props = defineProps<{
    title: string;
    confirmLabel: string;
    /** The times to start from: a run's own when changing them, else the last ones used. */
    start: Date | null;
    startTime: ClockTime;
    endTime: ClockTime | null;
}>();
const emit = defineEmits<{ close: [schedule?: Schedule] }>();

const { t, locale } = useI18n();
const format = useFormat();
/** Every half minute, so a start that has just passed is noticed. */
const now = useNow({ scheduler: (tick) => useIntervalFn(tick, 30_000) });

function toTime(clock: ClockTime): Time {
    const [hours = 0, minutes = 0] = clock.split(":").map(Number);
    return new Time(hours, minutes);
}

function toClock(time: Time | undefined, fallback: ClockTime): ClockTime {
    return time
        ? `${String(time.hour).padStart(2, "0")}:${String(time.minute).padStart(2, "0")}`
        : fallback;
}

const day = ref<Day>(props.start ? dayOf(props.start) : nextDay(props.startTime, new Date()));
// shallowRef: a deep ref would turn the Time object into a plain one, losing its class.
const startTime = shallowRef<Time>(
    toTime(props.start ? clockTimeOf(props.start) : props.startTime),
);
const pauses = ref<boolean>(props.endTime !== null);
const endTime = shallowRef<Time>(toTime(props.endTime ?? "06:00"));

const days = computed<SelectItem[]>(() => {
    const weekday = new Intl.DateTimeFormat(locale.value, { weekday: "long" });
    return dayChoices(now.value).map((choice, index) => {
        const name: string =
            index === 0
                ? t("schedule.today")
                : index === 1
                  ? t("schedule.tomorrow")
                  : weekday.format(planOf(choice, "12:00", null).start);
        return { value: choice, label: `${name} · ${format.date(choice)}` };
    });
});

const plan = computed<Plan>(() =>
    planOf(
        day.value,
        toClock(startTime.value, props.startTime),
        pauses.value ? toClock(endTime.value, "06:00") : null,
    ),
);
const past = computed<boolean>(() => plan.value.start <= now.value);

/** "Starts at 28.12.2026 02:00 and pauses by itself at 28.12.2026 06:00." */
const summary = computed<string>(() => {
    const start: string = format.moment(plan.value.start.toISOString());
    return plan.value.end === null
        ? t("schedule.summaryToEnd", { start })
        : t("schedule.summaryPauses", { start, end: format.moment(plan.value.end.toISOString()) });
});

function confirm(): void {
    if (past.value) {
        return;
    }
    emit("close", {
        start_at: plan.value.start.toISOString(),
        end_at: plan.value.end?.toISOString() ?? null,
    });
}
</script>

<template>
    <UModal :title="title" :close="{ onClick: () => emit('close') }">
        <template #body>
            <form class="flex flex-col gap-4" @submit.prevent="confirm">
                <div class="grid gap-4 sm:grid-cols-[1fr_auto]">
                    <UFormField :label="t('schedule.day')">
                        <USelect v-model="day" :items="days" class="w-full" data-schedule-day />
                    </UFormField>
                    <UFormField :label="t('schedule.startAt')">
                        <UInputTime
                            v-model="startTime"
                            :hour-cycle="24"
                            granularity="minute"
                            data-schedule-start
                        />
                    </UFormField>
                </div>
                <div class="flex flex-wrap items-center gap-3">
                    <USwitch v-model="pauses" :label="t('schedule.pauses')" data-schedule-pauses />
                    <UInputTime
                        v-model="endTime"
                        :hour-cycle="24"
                        granularity="minute"
                        :disabled="!pauses"
                        :aria-label="t('schedule.endAt')"
                        data-schedule-end
                    />
                </div>
                <p v-if="past" class="text-sm text-error" data-schedule-past>
                    {{ t("schedule.past") }}
                </p>
                <p v-else class="text-sm text-highlighted" data-schedule-summary>{{ summary }}</p>
                <p class="flex items-start gap-2 text-sm text-muted">
                    <UIcon name="i-lucide-laptop" class="mt-0.5 size-4 shrink-0" />
                    {{ t("jobs.keepAwake") }}
                </p>
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    :label="confirmLabel"
                    icon="i-lucide-calendar-clock"
                    :disabled="past"
                    data-schedule-confirm
                    @click="confirm"
                />
            </div>
        </template>
    </UModal>
</template>
