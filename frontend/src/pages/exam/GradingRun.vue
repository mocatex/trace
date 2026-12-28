<script setup lang="ts">
/**
 * The grading run on the Grading step: start it, follow it (Pause, Resume, Cancel), and how
 * many answers have which result; then how far the cohort pass is (it runs after the answers).
 * The counts follow the run while it goes. Once every answer has a result, the exam moves on
 * to the review by itself: `changed` reloads the exam.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { fetchGrading, startGrading, type Grading } from "@/api/grading";
import { FINISHED, type Job } from "@/api/jobs";
import InfoTip from "@/components/InfoTip.vue";
import JobProgress from "@/components/JobProgress.vue";
import { useGradingRuns } from "@/composables/useGradingRuns";
import { POLL_MS } from "@/composables/useJob";
import { useSchedule } from "@/composables/useSchedule";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import RunUsage from "@/pages/exam/RunUsage.vue";
import type { Schedule } from "@/schedule";

const props = defineProps<{
    exam: Exam;
    /** Changes when calibration examples were changed: the counts load again. */
    calibrationVersion?: number;
}>();
const emit = defineEmits<{
    changed: [];
    /** The counts changed (the run graded more): results shown elsewhere load again. */
    progress: [version: string];
    /** Whether no run was started and no answer has a result yet (known once loaded). */
    untouched: [value: boolean];
}>();

const { t } = useI18n();
const toast = useToast();
const grading = ref<Grading>();
const starting = ref<boolean>(false);

const run = computed<Job | null>(() => grading.value?.run ?? null);
const running = computed<boolean>(() => run.value !== null && !FINISHED.includes(run.value.status));
/** Answers the next run would grade: never graded, or graded on an older rubric or picture. */
const toGrade = computed<number>(() => (grading.value?.open ?? 0) + (grading.value?.stale ?? 0));
/** Exercises whose answers are all graded but whose cohort pass isn't made (or is out of date),
 * e.g. after a run was cancelled between the two. */
const cohortToDo = computed<number>(() => grading.value?.cohort.to_do ?? 0);
/** Calibration examples are on, but not every exercise's are graded yet: no run before. */
const calibrationMissing = computed<boolean>(() => {
    const found: Grading["calibration"] | undefined = grading.value?.calibration;
    return found !== undefined && found.on && found.ready < found.needed;
});
const canStart = computed<boolean>(
    () =>
        props.exam.status === "grading" &&
        !courseArchived(props.exam.course) &&
        !running.value &&
        !calibrationMissing.value &&
        toGrade.value + cohortToDo.value > 0,
);
const startLabel = computed<string>(() => {
    if (toGrade.value === 0) {
        return t("grading.startCohort", { n: cohortToDo.value }, cohortToDo.value);
    }
    return run.value
        ? t("grading.startAgain", { n: toGrade.value }, toGrade.value)
        : t("grading.start", { n: toGrade.value }, toGrade.value);
});

/** How far the cohort pass is: "Cohort pass: 3 of 6 exercises done". */
const cohortLine = computed<string | undefined>(() => {
    const found: Grading["cohort"] | undefined = grading.value?.cohort;
    if (!found) {
        return undefined;
    }
    if (!found.on) {
        return t("cohort.off");
    }
    const needed: number = found.to_do + found.waiting + found.done + found.failed;
    const parts: string[] = [t("cohort.progress", { done: found.done, n: needed }, needed)];
    if (found.failed > 0) {
        parts.push(t("cohort.failedCount", { n: found.failed }, found.failed));
    }
    if (found.too_few > 0) {
        parts.push(t("cohort.tooFewCount", { n: found.too_few }, found.too_few));
    }
    return parts.join(" · ");
});

interface Tile {
    key: string;
    count: number;
    /** Worth a look when not 0. */
    attention?: boolean;
}

/** No run was started and no answer has a result yet: the tiles would only show zeros. */
const untouched = computed<boolean | undefined>(() => {
    const found: Grading | undefined = grading.value;
    if (found === undefined) {
        return undefined; // not loaded yet
    }
    return run.value === null && found.graded + found.flagged + found.by_hand + found.stale === 0;
});
watch(untouched, (value) => {
    if (value !== undefined) {
        emit("untouched", value);
    }
});

const tiles = computed<Tile[]>(() => {
    const found: Grading | undefined = grading.value;
    if (!found) {
        return [];
    }
    return [
        { key: "graded", count: found.graded },
        { key: "flagged", count: found.flagged, attention: true },
        { key: "blank", count: found.blank },
        { key: "byHand", count: found.by_hand, attention: true },
        { key: "stale", count: found.stale },
        { key: "open", count: found.open },
    ];
});

// A run started, paused or ended here shows in the sidebar at once.
const runs = useGradingRuns();
watch(
    () => `${String(grading.value?.run?.id)} ${String(grading.value?.run?.status)}`,
    () => {
        runs.refresh();
    },
);

watch(grading, (found) => {
    if (found) {
        const { graded, blank, by_hand, flagged, stale, open, cohort } = found;
        const passes: number[] = [cohort.done, cohort.failed, cohort.to_do, cohort.waiting];
        emit("progress", [graded, blank, by_hand, flagged, stale, open, ...passes].join("-"));
    }
});

async function load(): Promise<void> {
    try {
        grading.value = await fetchGrading(props.exam.id);
    } catch {
        // Backend briefly unreachable: the next poll or visit shows it.
    }
}

let timer: ReturnType<typeof setTimeout> | undefined;
let stopped = false;

/** While a run is on its way, the counts follow it. */
function follow(): void {
    clearTimeout(timer);
    if (running.value && !stopped) {
        timer = setTimeout(() => {
            void load().then(follow);
        }, POLL_MS);
    }
}

watch(running, follow);
watch(
    () => [props.exam.id, props.exam.status, props.calibrationVersion],
    () => void load(),
    { immediate: true },
);
onBeforeUnmount(() => {
    stopped = true;
    clearTimeout(timer);
});

const askSchedule = useSchedule();

/** At a set time, e.g. at night, so the run doesn't use the daytime usage window. */
async function startLater(): Promise<void> {
    const chosen: Schedule | undefined = await askSchedule({
        title: t("schedule.title"),
        confirmLabel: t("schedule.confirm"),
    });
    if (chosen) {
        await start(chosen);
    }
}

async function start(schedule?: Schedule): Promise<void> {
    if (starting.value) {
        return;
    }
    starting.value = true;
    try {
        grading.value = await startGrading(props.exam.id, schedule);
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await load();
    } finally {
        starting.value = false;
    }
}

/** The run ended: the counts are final, and the exam may be in the review now. */
async function ended(): Promise<void> {
    await load();
    emit("changed");
}
</script>

<template>
    <section class="flex flex-col gap-4" data-grading-run>
        <div class="flex flex-wrap items-center justify-between gap-4">
            <h2 class="flex items-center gap-2 text-lg font-semibold text-highlighted">
                {{ t("grading.title") }}
                <InfoTip :text="t('grading.intro')" />
            </h2>
            <div v-if="canStart" class="flex flex-wrap gap-2">
                <UButton
                    :label="t('schedule.open')"
                    icon="i-lucide-calendar-clock"
                    color="neutral"
                    variant="outline"
                    :disabled="starting"
                    data-schedule-grading
                    @click="startLater"
                />
                <UButton
                    icon="i-lucide-sparkles"
                    :label="startLabel"
                    :loading="starting"
                    data-start-grading
                    @click="start()"
                />
            </div>
        </div>

        <p
            v-if="calibrationMissing && grading"
            class="flex items-center gap-2 text-sm text-muted"
            data-calibration-missing
        >
            <UIcon name="i-lucide-graduation-cap" class="size-4 shrink-0 text-warning" />
            {{
                t("calibration.notReady", {
                    ready: grading.calibration.ready,
                    n: grading.calibration.needed,
                })
            }}
        </p>

        <JobProgress
            v-if="run"
            :key="run.id"
            :job-id="run.id"
            :title="t('grading.runTitle')"
            schedulable
            @finished="ended"
        />
        <RunUsage v-if="running" />

        <dl
            v-if="grading && grading.answers > 0 && untouched === false"
            class="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6"
        >
            <div
                v-for="tile in tiles"
                :key="tile.key"
                class="flex flex-col gap-1 rounded-xl border border-default px-4 py-3"
                :class="tile.attention && tile.count > 0 ? 'border-warning/40 bg-warning/5' : ''"
                :data-tile="tile.key"
            >
                <dt class="text-sm text-muted">{{ t(`grading.counts.${tile.key}`) }}</dt>
                <dd
                    class="text-2xl font-semibold tabular-nums"
                    :class="tile.count > 0 ? 'text-highlighted' : 'text-dimmed'"
                >
                    {{ tile.count }}
                </dd>
            </div>
        </dl>
        <p v-if="grading && untouched" class="text-muted" data-ready-to-grade>
            {{ t("grading.readyToGrade", { n: grading.answers }, grading.answers) }}
        </p>
        <p v-else-if="grading" class="flex flex-wrap items-center gap-x-1 text-sm text-muted">
            <span>{{ t("grading.answers", { n: grading.answers }, grading.answers) }}</span>
            <template v-if="cohortLine">
                <span aria-hidden="true">·</span>
                <span data-cohort-line>{{ cohortLine }}</span>
                <InfoTip :text="t('cohort.info')" />
            </template>
        </p>

        <p
            v-if="exam.status === 'review'"
            class="flex items-start gap-2 rounded-xl border border-success/40 bg-success/5 p-4 text-pretty"
            data-graded
        >
            <UIcon name="i-lucide-circle-check" class="mt-0.5 size-5 shrink-0 text-success" />
            <span>{{ t("grading.done") }}</span>
        </p>
    </section>
</template>
