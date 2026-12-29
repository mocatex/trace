<script setup lang="ts">
/**
 * The review of an exam (spec §4.6): how far it is, then per exercise what there is to check
 * (ReviewGroupSection), decided on in the panel; or the table
 * of everyone's points and marks. "Continue" leads through everything to check in the panel, from
 * the first one still open, and ends in the table.
 */
import type { TabsItem } from "@nuxt/ui";
import { useLocalStorage } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { FINISHED } from "@/api/jobs";
import { fetchReview, type Review } from "@/api/review";
import AnswerResultPanel from "@/components/AnswerResultPanel.vue";
import JobProgress from "@/components/JobProgress.vue";
import LateExamButton from "@/components/LateExamButton.vue";
import LatePlans from "@/components/LatePlans.vue";
import ReviewGroupSection from "@/components/ReviewGroupSection.vue";
import ReviewTable from "@/components/ReviewTable.vue";
import { useExerciseRegrades } from "@/composables/useExerciseRegrades";
import { useLateExams } from "@/composables/useLateExams";
import { useResource } from "@/composables/useResource";
import { formsInUse } from "@/examState";
import { errorMessage } from "@/i18n";
import { showNames } from "@/results";
import {
    groupDone,
    nextOpen,
    isOpen,
    reviewDone,
    reviewGroups,
    reviewProgress,
    reviewStops,
    type Reviewing,
    type ReviewGroup,
    type ReviewProgress,
    type Stop,
} from "@/review";
import { paths } from "@/router/paths";
import { SWITCH_UI } from "@/switches";

import { useExamOfPage } from "./examContext";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();

const review = useResource<Review>(() => fetchReview(props.exam.id));
const { reload: reloadExam } = useExamOfPage();
const late = useLateExams(() => props.exam, reloadExam);

type View = "exercise" | "table";
const view = useLocalStorage<View>("trace-review-view", "exercise");
const views = computed<TabsItem[]>(() => [
    { label: t("review.byExercise"), value: "exercise" },
    { label: t("review.table"), value: "table" },
]);

const groups = computed<ReviewGroup[]>(() =>
    review.data.value ? reviewGroups(review.data.value) : [],
);
const progress = computed<ReviewProgress | undefined>(
    () => review.data.value && reviewProgress(review.data.value),
);
const done = computed<boolean>(() => progress.value !== undefined && reviewDone(progress.value));

/** The step bar ticks the review, or takes the tick back. */
watch(
    () => review.data.value && done.value,
    (isDone) => {
        if (isDone !== undefined && isDone !== props.exam.review_done) {
            void reloadExam();
        }
    },
);

/** What the guided review leads through, and the first of it still open. */
const steps = computed<Stop[]>(() => (review.data.value ? reviewStops(review.data.value) : []));
const left = computed<number>(
    () => steps.value.filter((stop) => review.data.value && isOpen(review.data.value, stop)).length,
);
const next = computed<Stop | undefined>(
    () => review.data.value && nextOpen(steps.value, review.data.value),
);

/** What the panel shows, and the order ← and → go through: the guided review as it is now (an
 * exercise graded again brings new stops), unless it was opened from a list of its own. */
const shown = ref<Stop>();
const ownList = ref<Stop[]>();
const order = computed<Stop[]>(() => ownList.value ?? steps.value);
function open(stop: Stop, among?: Stop[]): void {
    ownList.value = (among ?? steps.value).includes(stop) ? among : [stop];
    shown.value = stop;
}
/** The guided review is through: on to the marks. */
function finished(): void {
    if (ownList.value === undefined) {
        view.value = "table";
    }
}

const { finished: regraded } = useExerciseRegrades(review.data, () => review.reload());

function labelOf(exerciseId: number): string {
    return review.data.value?.exercises.find((e) => e.exercise_id === exerciseId)?.label ?? "";
}

const reviewing = computed<Reviewing | undefined>(
    () => review.data.value && { examId: props.exam.id, review: review.data.value, goOn: true },
);

/** The variant's letter, once a second one is in use. */
function variantOf(formExercise: number): string | undefined {
    if (formsInUse(props.exam).length < 2) {
        return undefined;
    }
    const form = props.exam.forms.find((f) => f.exercises.some((e) => e.id === formExercise));
    return form?.kind === "variant" ? (form.label ?? undefined) : undefined;
}

function titleOf({ exercise }: ReviewGroup): string {
    const variant: string | undefined = variantOf(exercise.exercise_id);
    const label: string = t("regions.check.exercise", { label: exercise.label });
    return variant ? `${variant} · ${label}` : label;
}
</script>

<template>
    <div class="flex flex-col gap-8" data-review>
        <UAlert
            v-if="review.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(review.error.value)"
        />
        <USkeleton v-else-if="!progress" class="h-24 w-full" />
        <template v-else>
            <section class="flex flex-col gap-4 rounded-xl p-5 ring-1 ring-default">
                <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
                    <div class="flex min-w-64 flex-1 flex-col gap-2">
                        <p class="flex flex-wrap items-baseline gap-x-2 text-sm text-muted">
                            <span
                                class="text-lg font-semibold text-highlighted"
                                data-review-progress
                                >{{
                                    done
                                        ? t("review.done")
                                        : t("review.progress", {
                                              n: progress.checked,
                                              of: progress.answers,
                                          })
                                }}</span
                            >
                            <span v-if="progress.observations > 0 && !done" data-seen-progress
                                >·
                                {{
                                    t("review.observations", {
                                        n: progress.seen,
                                        of: progress.observations,
                                    })
                                }}</span
                            >
                        </p>
                        <UProgress
                            :model-value="progress.checked + progress.seen"
                            :max="Math.max(progress.answers + progress.observations, 1)"
                            size="sm"
                        />
                    </div>
                    <UButton
                        v-if="next !== undefined"
                        size="lg"
                        icon="i-lucide-play"
                        :label="
                            progress.checked + progress.seen === 0
                                ? t('review.start')
                                : t('review.continue', { n: left })
                        "
                        data-continue
                        @click="open(next)"
                    />
                    <UButton
                        v-else-if="done"
                        size="lg"
                        icon="i-lucide-file-text"
                        :label="t('review.toReports')"
                        :to="paths.exam(exam.id, 'reports')"
                        data-to-reports
                    />
                </div>
                <p
                    v-if="progress.outOfDate > 0"
                    class="flex flex-wrap items-center gap-2 text-sm text-warning"
                    data-out-of-date-note
                >
                    <UIcon name="i-lucide-history" class="size-4 shrink-0" />
                    {{ t("review.outOfDate", { n: progress.outOfDate }, progress.outOfDate) }}
                    <UButton
                        size="xs"
                        color="neutral"
                        variant="outline"
                        :label="t('review.toGrading')"
                        :to="paths.exam(exam.id, 'grading')"
                    />
                </p>
            </section>

            <LatePlans :exam="exam" :late="late" />

            <JobProgress
                v-for="{ exercise_id: id, job } in review.data.value?.regrades"
                :key="job.id"
                :job-id="job.id"
                :title="t('observationActions.regrading', { label: labelOf(id) })"
                :unfinished="!FINISHED.includes(job.status)"
                data-regrade-progress
                @finished="(ended) => void regraded(id, ended)"
            />
            <JobProgress
                v-for="job in review.data.value?.grading"
                :key="job.id"
                :job-id="job.id"
                :title="t('review.stillGrading')"
                unfinished
                data-grading-progress
                @finished="void review.reload()"
            />

            <div class="flex flex-wrap items-center justify-between gap-4">
                <UTabs
                    v-model="view"
                    :items="views"
                    :content="false"
                    variant="pill"
                    color="neutral"
                    size="sm"
                    :ui="SWITCH_UI"
                    :aria-label="t('review.view')"
                    data-review-view
                />
                <div class="flex flex-wrap items-center gap-4">
                    <LateExamButton :late="late" variant="ghost" />
                    <USwitch v-model="showNames" :label="t('results.showNames')" size="sm" />
                </div>
            </div>

            <ReviewTable
                v-if="view === 'table' && review.data.value"
                :forms="formsInUse(exam)"
                :review="review.data.value"
                @open="open"
                @renamed="review.reload"
            />

            <div v-if="view === 'exercise' && review.data.value" class="flex flex-col gap-6">
                <ReviewGroupSection
                    v-for="group in groups"
                    :key="group.exercise.exercise_id"
                    :group="group"
                    :title="titleOf(group)"
                    :done="groupDone(review.data.value, group)"
                    @open="(stop) => open(stop)"
                />
            </div>
        </template>

        <AnswerResultPanel
            v-model:stop="shown"
            :order="order"
            :reviewing="reviewing"
            @changed="void review.reload()"
            @reviewed="(found) => (review.data.value = found)"
            @finished="finished"
        />
    </div>
</template>
