<script setup lang="ts">
/**
 * A background job's progress: its state in words, a bar with "12 / 30", and Pause, Resume
 * and Cancel (and with `schedulable`: Start now, Change time, Schedule…). Updates every second until the job is finished; `finished` is emitted once
 * when it ends (e.g. to reload the pages it rendered).
 */
import type { BadgeProps } from "@nuxt/ui";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Job, JobStatus } from "@/api/jobs";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useJob } from "@/composables/useJob";
import { useSchedule } from "@/composables/useSchedule";

const props = defineProps<{
    jobId: number;
    title: string;
    /** A waiting or paused job can get a new time: Start now, Change time, Schedule…
     * (grading runs; spec §4.5). */
    schedulable?: boolean;
}>();
const emit = defineEmits<{ finished: [job: Job] }>();

const { t } = useI18n();
const format = useFormat();
const confirm = useConfirm();
const askSchedule = useSchedule();
const { job, pause, resume, schedule, cancel } = useJob(
    () => props.jobId,
    (ended) => {
        emit("finished", ended);
    },
);

interface Look {
    icon: string;
    /** The bar's color. */
    color: NonNullable<BadgeProps["color"]>;
    /** The icon's color, written out so Tailwind finds the class. */
    text: string;
    spin?: boolean;
}

const LOOK: Record<JobStatus, Look> = {
    scheduled: { icon: "i-lucide-calendar-clock", color: "neutral", text: "text-muted" },
    queued: { icon: "i-lucide-hourglass", color: "neutral", text: "text-muted" },
    running: { icon: "i-lucide-loader-circle", color: "primary", text: "text-primary", spin: true },
    pausing: { icon: "i-lucide-loader-circle", color: "warning", text: "text-warning", spin: true },
    paused: { icon: "i-lucide-circle-pause", color: "warning", text: "text-warning" },
    cancelling: {
        icon: "i-lucide-loader-circle",
        color: "neutral",
        text: "text-muted",
        spin: true,
    },
    done: { icon: "i-lucide-circle-check", color: "success", text: "text-success" },
    failed: { icon: "i-lucide-circle-x", color: "error", text: "text-error" },
    cancelled: { icon: "i-lucide-ban", color: "neutral", text: "text-muted" },
};

const look = computed<Look>(() => LOOK[job.value?.status ?? "queued"]);

/** "14:30" (today) or "13.01.2027 02:00"; "" if there's no such time. */
function time(timestamp: string | null): string {
    return timestamp ? format.moment(timestamp) : "";
}

/** What's happening, in words: "Paused: usage limit reached; continues at 14:30". */
const stateLine = computed<string>(() => {
    const current: Job | undefined = job.value;
    if (!current) {
        return "";
    }
    let line: string;
    if (current.status === "paused" && current.pause_reason === "end_time") {
        line = t("jobs.state.pausedEndTime");
    } else if (current.status === "paused" && current.pause_reason === "usage_limit") {
        line = t("jobs.state.pausedUsageLimit", { time: time(current.resume_after) });
    } else if (current.status === "paused" && current.pause_reason === "missed_window") {
        line = t("jobs.state.pausedMissedWindow");
    } else {
        line = t(`jobs.state.${current.status}`, { time: time(current.start_at) });
    }
    const waiting: boolean = ["scheduled", "queued", "running"].includes(current.status);
    return current.end_at && waiting
        ? `${line} · ${t("jobs.endsAt", { time: time(current.end_at) })}`
        : line;
});

/** 0–100; null (a moving bar) only while it runs and the number of steps isn't known yet. */
const percent = computed<number | null>(() => {
    const current: Job | undefined = job.value;
    if (current?.total) {
        return Math.round((current.done / current.total) * 100);
    }
    if (current?.status === "done") {
        return 100;
    }
    return current?.status === "running" ? null : 0; // waiting: an empty bar, not a busy one
});

const canPause = computed<boolean>(() => ["queued", "running"].includes(job.value?.status ?? ""));
const canResume = computed<boolean>(() => job.value?.status === "paused");
const canCancel = computed<boolean>(() =>
    ["scheduled", "queued", "running", "pausing", "paused"].includes(job.value?.status ?? ""),
);

const waiting = computed<boolean>(() => props.schedulable && job.value?.status === "scheduled");
const canSchedule = computed<boolean>(() => props.schedulable && job.value?.status === "paused");

/** A new time for a waiting run ("Change time") or a paused one ("Schedule…"). */
async function newTime(): Promise<void> {
    const current: Job | undefined = job.value;
    if (!current) {
        return;
    }
    const chosen = await askSchedule({
        title: t(waiting.value ? "schedule.changeTitle" : "schedule.title"),
        confirmLabel: t("schedule.confirm"),
        current: waiting.value ? current : undefined,
    });
    if (chosen) {
        await schedule(chosen.start_at, chosen.end_at);
    }
}

async function askCancel(): Promise<void> {
    const sure: boolean = await confirm({
        title: t("jobs.cancelTitle"),
        description: t("jobs.cancelText"),
        confirmLabel: t("jobs.cancelConfirm"),
        cancelLabel: t("jobs.keepRunning"),
    });
    if (sure) {
        await cancel();
    }
}
</script>

<template>
    <div
        class="flex flex-col gap-3 rounded-xl border border-default bg-default p-4"
        :aria-busy="look.spin ? 'true' : 'false'"
    >
        <div class="flex items-start gap-3">
            <UIcon
                :name="look.icon"
                class="mt-0.5 size-5 shrink-0"
                :class="[look.text, { 'animate-spin': look.spin }]"
            />
            <!-- The buttons go below the text when the card is narrow, not the text into a sliver. -->
            <div class="flex min-w-0 flex-1 flex-wrap items-start justify-between gap-x-3 gap-y-2">
                <div class="flex min-w-48 flex-1 flex-col">
                    <p class="font-semibold text-highlighted">{{ title }}</p>
                    <p class="text-sm text-muted" role="status">{{ stateLine }}</p>
                </div>
                <div class="flex flex-wrap gap-2">
                    <UButton
                        v-if="canPause"
                        :label="t('jobs.pause')"
                        icon="i-lucide-pause"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        @click="pause"
                    />
                    <UButton
                        v-if="waiting"
                        :label="t('schedule.startNow')"
                        icon="i-lucide-play"
                        size="sm"
                        data-start-now
                        @click="schedule(null, null)"
                    />
                    <UButton
                        v-if="waiting"
                        :label="t('schedule.change')"
                        icon="i-lucide-calendar-clock"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        data-change-time
                        @click="newTime"
                    />
                    <UButton
                        v-if="canResume"
                        :label="t('jobs.resume')"
                        icon="i-lucide-play"
                        size="sm"
                        @click="resume"
                    />
                    <UButton
                        v-if="canSchedule"
                        :label="t('schedule.open')"
                        icon="i-lucide-calendar-clock"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        data-schedule-again
                        @click="newTime"
                    />
                    <UButton
                        v-if="canCancel"
                        :label="t('jobs.cancel')"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        @click="askCancel"
                    />
                </div>
            </div>
        </div>
        <template v-if="job">
            <UProgress :model-value="percent" :color="look.color" size="sm" />
            <div class="flex justify-between text-sm text-muted tabular-nums">
                <span>{{ t("jobs.progress", { done: job.done, total: job.total ?? "–" }) }}</span>
                <span v-if="job.total">{{ percent }} %</span>
            </div>
            <p v-if="job.status === 'scheduled'" class="flex items-start gap-2 text-sm text-muted">
                <UIcon name="i-lucide-laptop" class="mt-0.5 size-4 shrink-0" />
                {{ t("jobs.keepAwake") }}
            </p>
            <p v-if="job.error" class="text-sm text-error">{{ job.error }}</p>
        </template>
    </div>
</template>
