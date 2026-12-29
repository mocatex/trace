<script setup lang="ts">
/**
 * A background job's progress: its state in words, a bar with "12 / 30", and Pause, Resume
 * and Cancel (and with `schedulable`: Start now, Change time, Schedule…). Updates every second until the job is finished; `finished` is emitted once
 * when it ends (e.g. to reload the pages it rendered).
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Job } from "@/api/jobs";
import { useConfirm } from "@/composables/useConfirm";
import { useJob } from "@/composables/useJob";
import { JOB_LOOK, jobPercent, useJobState, type JobLook } from "@/composables/useJobState";
import { useSchedule } from "@/composables/useSchedule";

const props = defineProps<{
    jobId: number;
    title: string;
    /** A waiting or paused job can get a new time: Start now, Change time, Schedule…
     * (grading runs; spec §4.5). */
    schedulable?: boolean;
    /** It wasn't finished when the page loaded: `finished` comes even if it ends before its
     * progress is first asked for. */
    unfinished?: boolean;
}>();
const emit = defineEmits<{ finished: [job: Job] }>();

const { t } = useI18n();
const jobState = useJobState();
const confirm = useConfirm();
const askSchedule = useSchedule();
const { job, pause, resume, schedule, cancel } = useJob(
    () => props.jobId,
    (ended) => {
        emit("finished", ended);
    },
    props.unfinished,
);

const look = computed<JobLook>(() => JOB_LOOK[job.value?.status ?? "queued"]);
const stateLine = computed<string>(() => (job.value ? jobState.line(job.value) : ""));
const percent = computed<number | null>(() => jobPercent(job.value));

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
