<script setup lang="ts">
/**
 * The grading runs in the sidebar (spec §4.5), above Settings: each with its exam's code and
 * title, a thin bar with "28 / 33" and its state. A click opens the exam's Grading step; × puts
 * away a run that has ended. Also the browser tab's title ("28 % · TRACE"), so the progress
 * shows from other tabs. Shown only while there's a run to show (useGradingRuns).
 */
import { useTitle } from "@vueuse/core";
import { computed, onBeforeUnmount, onMounted } from "vue";
import { useI18n } from "vue-i18n";

import type { RecentRun } from "@/api/grading";
import type { JobStatus } from "@/api/jobs";
import { ended, useGradingRuns } from "@/composables/useGradingRuns";
import { JOB_LOOK, jobPercent, useJobState } from "@/composables/useJobState";
import { paths } from "@/router/paths";

/** The page's own title (index.html). */
const APP_TITLE = "TRACE";
const ACTIVE: readonly JobStatus[] = ["queued", "running", "pausing", "cancelling"];

const { t } = useI18n();
const jobState = useJobState();
const { shown, poll, dismiss } = useGradingRuns();

let stop: (() => void) | undefined;
onMounted(() => {
    stop = poll();
});
onBeforeUnmount(() => {
    stop?.();
});

/** Most important first: a run's progress, then what has ended unseen, paused, waiting. */
function tabLabel(runs: RecentRun[]): string | undefined {
    const active: RecentRun[] = runs.filter((run) => ACTIVE.includes(run.job.status));
    if (active.length > 0) {
        const total: number = active.reduce((sum, run) => sum + (run.job.total ?? 0), 0);
        const done: number = active.reduce((sum, run) => sum + run.job.done, 0);
        return total > 0
            ? t("runs.tab.progress", { percent: Math.floor((done / total) * 100) })
            : t("runs.tab.starting");
    }
    const has = (status: JobStatus): boolean => runs.some((run) => run.job.status === status);
    if (has("failed")) {
        return t("runs.tab.failed");
    }
    if (has("done")) {
        return t("runs.tab.done");
    }
    if (has("paused")) {
        return t("runs.tab.paused");
    }
    const next: string | undefined = runs
        .map((run) => (run.job.status === "scheduled" ? run.job.start_at : null))
        .filter((at): at is string => at !== null)
        .toSorted()[0];
    return next ? t("runs.tab.scheduled", { time: jobState.time(next) }) : undefined;
}

useTitle(
    computed<string>(() => {
        const label: string | undefined = tabLabel(shown.value);
        return label ? `${label} · ${APP_TITLE}` : APP_TITLE;
    }),
);
</script>

<template>
    <section
        v-if="shown.length > 0"
        class="flex flex-col gap-1.5 pb-2"
        :aria-label="t('runs.label')"
    >
        <div
            v-for="run in shown"
            :key="run.job.id"
            class="relative"
            :data-run="run.job.id"
            :data-status="run.job.status"
        >
            <RouterLink
                :to="paths.exam(run.exam.id, 'grading')"
                class="block rounded-lg border border-default bg-default px-2.5 py-2 transition-colors hover:bg-elevated focus-visible:outline-2 focus-visible:outline-primary"
                :title="jobState.line(run.job)"
                data-run-link
            >
                <span class="flex items-center gap-1.5" :class="{ 'pr-5': ended(run) }">
                    <UIcon
                        :name="JOB_LOOK[run.job.status].icon"
                        class="size-4 shrink-0"
                        :class="[
                            JOB_LOOK[run.job.status].text,
                            { 'animate-spin': JOB_LOOK[run.job.status].spin },
                        ]"
                    />
                    <span class="min-w-0 truncate text-sm font-medium text-highlighted">
                        {{ run.exam.code }}
                    </span>
                </span>
                <span class="block truncate text-xs text-muted">{{ run.exam.title }}</span>
                <UProgress
                    :model-value="jobPercent(run.job)"
                    :color="JOB_LOOK[run.job.status].color"
                    size="xs"
                    class="mt-2"
                />
                <span class="mt-1 flex items-baseline justify-between gap-2 text-xs">
                    <span class="truncate" :class="JOB_LOOK[run.job.status].text" data-run-state>
                        {{ jobState.short(run.job) }}
                    </span>
                    <span
                        v-if="run.job.total"
                        class="shrink-0 text-muted tabular-nums"
                        data-run-count
                    >
                        {{ run.job.done }} / {{ run.job.total }}
                    </span>
                </span>
            </RouterLink>
            <UButton
                v-if="ended(run)"
                icon="i-lucide-x"
                size="xs"
                color="neutral"
                variant="ghost"
                class="absolute top-1.5 right-1.5"
                :aria-label="t('runs.dismiss', { code: run.exam.code })"
                data-dismiss
                @click="dismiss(run.job.id)"
            />
        </div>
    </section>
</template>
