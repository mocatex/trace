<script setup lang="ts">
/**
 * The grading run on the Grading step: start it, follow it (Pause, Resume, Cancel), and in one
 * line how many answers have which result and how many exercises the cohort pass compared. The
 * line follows the run while it goes. Once every answer has a result, the exam moves on to the
 * review by itself (`changed` reloads the exam); there, a run does what went out of date.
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
import { paths } from "@/router/paths";
import type { Schedule } from "@/schedule";

const props = defineProps<{
    exam: Exam;
    /** Changes when calibration examples or single answers changed: the counts load again. */
    refresh?: number;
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
        ["grading", "review"].includes(props.exam.status) &&
        !courseArchived(props.exam.course) &&
        !running.value &&
        !calibrationMissing.value &&
        toGrade.value + cohortToDo.value > 0,
);
const startLabel = computed<string>(() => {
    const again: boolean = props.exam.status === "review";
    if (toGrade.value === 0) {
        const key: string = again ? "grading.startCohortAgain" : "grading.startCohort";
        return t(key, { n: cohortToDo.value }, cohortToDo.value);
    }
    return run.value && !again
        ? t("grading.startAgain", { n: toGrade.value }, toGrade.value)
        : t("grading.start", { n: toGrade.value }, toGrade.value);
});

/** The run's card shows while there is something to do about the run; one that is done or
 * cancelled is told by the line below it. */
const showsRun = computed<boolean>(
    () => run.value !== null && !["done", "cancelled"].includes(run.value.status),
);
const complete = computed<boolean>(
    () => !running.value && toGrade.value + cohortToDo.value === 0 && run.value?.status === "done",
);

/** That this step only shows results: deciding on them comes in the review. */
const nothingToDo = computed<string | undefined>(() => {
    if (props.exam.is_evaluation || untouched.value !== false || canStart.value) {
        return undefined;
    }
    if (props.exam.status === "review") {
        return t("grading.nothingToDo.review");
    }
    return running.value ? t("grading.nothingToDo.running") : undefined;
});

interface Part {
    key: string;
    text: string;
    /** Worth a look. */
    attention?: boolean;
}

/** The results in one line: "33 answers graded · 3 with a flag · 2 of 3 exercises compared".
 * Only what there is any of. */
const summary = computed<Part[]>(() => {
    const found: Grading | undefined = grading.value;
    if (!found) {
        return [];
    }
    const { cohort } = found;
    const compared: number = cohort.to_do + cohort.waiting + cohort.done + cohort.failed;
    const part = (key: string, n: number, attention = false): Part[] =>
        n > 0 ? [{ key, text: t(`grading.summary.${key}`, { n }, n), attention }] : [];
    return [
        { key: "graded", text: t("grading.summary.graded", { n: found.graded }, found.graded) },
        ...part("flagged", found.flagged),
        ...part("byHand", found.by_hand),
        ...part("blank", found.blank),
        ...part("stale", found.stale),
        ...part("open", found.open),
        ...(cohort.on && compared > 0
            ? [
                  {
                      key: "compared",
                      text: t(
                          "grading.summary.compared",
                          { done: cohort.done, n: compared },
                          compared,
                      ),
                  },
              ]
            : []),
        ...part("compareFailed", cohort.failed, true),
        ...(cohort.on ? part("tooFew", cohort.too_few) : []),
        ...(cohort.on ? [] : [{ key: "cohortOff", text: t("cohort.off") }]),
    ];
});

/** No run was started and no answer has a result yet: the line would only say 0. */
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

watch(running, (now, before) => {
    follow();
    if (before && !now) {
        emit("changed"); // the run ended: the exam may be in the review now
    }
});
watch(
    () => [props.exam.id, props.exam.status, props.refresh],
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
</script>

<template>
    <section class="flex flex-col gap-4" data-grading-run>
        <div
            v-if="nothingToDo"
            class="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg bg-elevated/50 px-4 py-3 text-sm"
            data-nothing-to-do
        >
            <UIcon name="i-lucide-coffee" class="size-5 shrink-0 text-muted" />
            <p class="min-w-60 flex-1 text-highlighted">{{ nothingToDo }}</p>
            <UButton
                v-if="exam.status === 'review'"
                trailing-icon="i-lucide-arrow-right"
                :label="t('grading.toReview')"
                :to="paths.exam(exam.id, 'review')"
                data-to-review
            />
        </div>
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
            v-if="run && showsRun"
            :key="run.id"
            :job-id="run.id"
            :title="t('grading.runTitle')"
            schedulable
            @finished="load"
        />
        <RunUsage v-if="running" />

        <p v-if="grading && untouched" class="text-muted" data-ready-to-grade>
            {{ t("grading.readyToGrade", { n: grading.answers }, grading.answers) }}
        </p>
        <p
            v-else-if="grading && untouched === false"
            class="flex flex-wrap items-center gap-x-1.5 text-muted"
            data-summary
        >
            <UIcon
                v-if="complete"
                name="i-lucide-circle-check"
                class="size-5 shrink-0 text-success"
                data-complete
            />
            <template v-for="(part, i) in summary" :key="part.key">
                <span v-if="i > 0" aria-hidden="true">·</span>
                <span
                    class="tabular-nums"
                    :class="{
                        'font-medium text-highlighted': i === 0,
                        'text-warning': part.attention,
                    }"
                    :data-part="part.key"
                    >{{ part.text }}</span
                >
            </template>
            <InfoTip :text="t('cohort.info')" />
        </p>
    </section>
</template>
