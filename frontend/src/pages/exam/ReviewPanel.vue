<script setup lang="ts">
/**
 * The review of an exam (spec §4.6): how far it is, then per exercise (or per student) the
 * answers to check, the blank ones to confirm together, and the AI's observations to tick off.
 * "Continue" leads through all of them in the panel, from the first one still open.
 */
import type { TabsItem } from "@nuxt/ui";
import { useToast } from "@nuxt/ui/composables";
import { useLocalStorage } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import { FINISHED } from "@/api/jobs";
import {
    approveGrades,
    fetchReview,
    seeObservation,
    takeBackApprovals,
    type Review,
} from "@/api/review";
import AnswerResultPanel from "@/components/AnswerResultPanel.vue";
import BlankAnswers from "@/components/BlankAnswers.vue";
import CohortObservations from "@/components/CohortObservations.vue";
import JobProgress from "@/components/JobProgress.vue";
import ReviewAnswerCard from "@/components/ReviewAnswerCard.vue";
import { useExerciseRegrades } from "@/composables/useExerciseRegrades";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { showNames, whose } from "@/results";
import {
    nextOpen,
    isOpen,
    reviewDone,
    reviewGroups,
    reviewProgress,
    reviewStops,
    type Reviewing,
    type ReviewGroup,
    type ReviewOrder,
    type ReviewProgress,
    type Stop,
} from "@/review";
import { paths } from "@/router/paths";
import { SWITCH_UI } from "@/switches";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();
const toast = useToast();

const review = useResource<Review>(() => fetchReview(props.exam.id));

const orderBy = useLocalStorage<ReviewOrder>("trace-review-order", "exercise");
const orders = computed<TabsItem[]>(() => [
    { label: t("review.byExercise"), value: "exercise" },
    { label: t("review.byStudent"), value: "student" },
]);

const groups = computed<ReviewGroup[]>(() =>
    review.data.value ? reviewGroups(review.data.value, orderBy.value) : [],
);
const progress = computed<ReviewProgress | undefined>(
    () => review.data.value && reviewProgress(review.data.value),
);
const done = computed<boolean>(() => progress.value !== undefined && reviewDone(progress.value));

/** What the guided review leads through, and the first of it still open. */
const steps = computed<Stop[]>(() =>
    review.data.value ? reviewStops(review.data.value, orderBy.value) : [],
);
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

const { finished: regraded } = useExerciseRegrades(review.data, () => review.reload());

function labelOf(exerciseId: number): string {
    return review.data.value?.exercises.find((e) => e.exercise_id === exerciseId)?.label ?? "";
}

const reviewing = computed<Reviewing | undefined>(
    () => review.data.value && { examId: props.exam.id, review: review.data.value, goOn: true },
);
/** By student, the observations (they are about an exercise) come before the copies. */
const observedByStudent = computed<ExerciseAnswers[]>(() =>
    orderBy.value === "student"
        ? (review.data.value?.exercises.filter((e) => e.observations.length > 0) ?? [])
        : [],
);

const busy = ref<boolean>(false);
async function change(action: () => Promise<Review>): Promise<void> {
    if (busy.value) {
        return;
    }
    busy.value = true;
    try {
        review.data.value = await action();
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        void review.reload();
    } finally {
        busy.value = false;
    }
}

function variantOf(formExercise: number): string | undefined {
    const form = props.exam.forms.find((f) => f.exercises.some((e) => e.id === formExercise));
    return form?.kind === "variant" ? (form.label ?? undefined) : undefined;
}

function titleOf(group: ReviewGroup): string {
    if (group.exercise) {
        const variant: string | undefined = variantOf(group.exercise.exercise_id);
        const label: string = t("regions.check.exercise", { label: group.exercise.label });
        return variant ? `${variant} · ${label}` : label;
    }
    return t("regions.copy", { n: group.copy?.copy_number ?? 0 });
}

function subtitleOf(group: ReviewGroup): string {
    const copy: AnswerResult | undefined = group.copy;
    return copy ? whose(copy, showNames.value) : (group.exercise?.title ?? "");
}

function checkedIn(group: ReviewGroup): number {
    return [...group.single, ...group.blank].filter((a) => a.item.state !== "open").length;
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

            <JobProgress
                v-for="{ exercise_id: id, job } in review.data.value?.regrades"
                :key="job.id"
                :job-id="job.id"
                :title="t('observationActions.regrading', { label: labelOf(id) })"
                :unfinished="!FINISHED.includes(job.status)"
                data-regrade-progress
                @finished="(ended) => void regraded(id, ended)"
            />

            <div class="flex flex-wrap items-center justify-between gap-4">
                <UTabs
                    v-model="orderBy"
                    :items="orders"
                    :content="false"
                    variant="pill"
                    color="neutral"
                    size="sm"
                    :ui="SWITCH_UI"
                    :aria-label="t('review.order')"
                    data-review-order
                />
                <USwitch v-model="showNames" :label="t('results.showNames')" size="sm" />
            </div>

            <CohortObservations
                v-for="exercise in observedByStudent"
                :key="exercise.exercise_id"
                :found="exercise"
                :title="t('review.observationsTitle', { label: exercise.label })"
                tickable
                @open="
                    (id) =>
                        open(
                            id,
                            exercise.answers.map((a) => a.sheet_id),
                        )
                "
                @seen="(id, seen) => void change(() => seeObservation(exam.id, id, seen))"
            />

            <section
                v-for="group in groups"
                :key="group.key"
                class="flex flex-col gap-3"
                :data-review-group="group.key"
            >
                <h2 class="flex items-baseline gap-2 font-semibold text-highlighted">
                    {{ titleOf(group) }}
                    <span
                        class="min-w-0 truncate text-sm font-normal text-muted"
                        :class="{ 'font-mono': group.copy && !(showNames && group.copy.student) }"
                        >{{ subtitleOf(group) }}</span
                    >
                    <span
                        v-if="group.single.length + group.blank.length > 0"
                        class="ms-auto shrink-0 text-sm font-normal text-muted tabular-nums"
                        >{{
                            t("review.groupProgress", {
                                n: checkedIn(group),
                                of: group.single.length + group.blank.length,
                            })
                        }}</span
                    >
                </h2>
                <p v-if="group.single.length + group.blank.length === 0" class="text-sm text-muted">
                    {{ t("review.nothing") }}
                </p>
                <ul
                    v-if="group.single.length > 0"
                    class="grid gap-2"
                    style="grid-template-columns: repeat(auto-fill, minmax(19rem, 1fr))"
                >
                    <li v-for="found in group.single" :key="found.item.sheet_id">
                        <ReviewAnswerCard
                            :of="found"
                            :by-student="orderBy === 'student'"
                            @open="open(found.item.sheet_id)"
                        />
                    </li>
                </ul>
                <BlankAnswers
                    v-if="group.blank.length > 0"
                    :answers="group.blank"
                    :busy="busy"
                    @open="
                        (id) =>
                            open(
                                id,
                                group.blank.map((a) => a.item.sheet_id),
                            )
                    "
                    @confirm="(ids) => void change(() => approveGrades(exam.id, ids))"
                    @undo="(ids) => void change(() => takeBackApprovals(exam.id, ids))"
                />
                <CohortObservations
                    v-if="group.exercise && group.exercise.cohort !== 'too_few'"
                    :found="group.exercise"
                    tickable
                    @open="(id) => open(id, group.exercise?.answers.map((a) => a.sheet_id) ?? [])"
                    @seen="(id, seen) => void change(() => seeObservation(exam.id, id, seen))"
                />
            </section>
        </template>

        <AnswerResultPanel
            v-model:stop="shown"
            :order="order"
            :reviewing="reviewing"
            @changed="void review.reload()"
            @reviewed="(found) => (review.data.value = found)"
        />
    </div>
</template>
