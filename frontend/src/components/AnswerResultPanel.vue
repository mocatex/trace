<script setup lang="ts">
/**
 * One answer's result in full, in a side panel over the results: the exercise with its sample
 * solution (S hides it), the picture as the AI got it and what the AI made of it, and, folded,
 * the AI calls behind it. ← and → go through `order`. "Grade again" sends the answer to the AI
 * once more, with an optional note from the teacher that stays with the answer; `changed` once
 * that grade is in, also if another answer is shown by then.
 *
 * While the exam is reviewed (`reviewing`), the panel also shows an exercise's observations and
 * its blank answers (review.ts, `Stop`), and a bar at the bottom decides: approve or confirm
 * (Enter), own points (E), what to do about an observation (nothing: Enter, full points: P, grade
 * again: G), take the last decision back (Z).
 */
import { useToast } from "@nuxt/ui/composables";
import { useEventListener, useLocalStorage, useMediaQuery } from "@vueuse/core";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchAnswerDetail, type AnswerDetail, type AnswerResult } from "@/api/grading";
import type { Review } from "@/api/review";
import AnswerCalls from "@/components/answer/AnswerCalls.vue";
import AnswerGrade from "@/components/answer/AnswerGrade.vue";
import AnswerPictures from "@/components/answer/AnswerPictures.vue";
import AnswerThumbs from "@/components/answer/AnswerThumbs.vue";
import ExampleGrade from "@/components/answer/ExampleGrade.vue";
import ExerciseAside from "@/components/answer/ExerciseAside.vue";
import { FORM_ID } from "@/components/answer/panelForm";
import ReviewBar from "@/components/answer/ReviewBar.vue";
import ReviewObservations from "@/components/answer/ReviewObservations.vue";
import TeacherNote from "@/components/answer/TeacherNote.vue";
import { useFormat } from "@/composables/useFormat";
import { isRegrading, useRegrades } from "@/composables/useRegrades";
import { useResource } from "@/composables/useResource";
import { useReviewing, type OpenForm } from "@/composables/useReviewing";
import { errorMessage } from "@/i18n";
import { resultLook, showNames } from "@/results";
import type { Reviewing, Stop } from "@/review";

const props = defineProps<{
    /** What ← and → go through: the answers in the grid's order, or the guided review. */
    order: Stop[];
    /** The exam is being reviewed: what is shown can be decided on. */
    reviewing?: Reviewing;
}>();
/** What is shown; undefined: the panel is closed. */
const stop = defineModel<Stop | undefined>("stop");
const emit = defineEmits<{
    /** An answer was graded again (or its note changed): results shown elsewhere load again. */
    changed: [];
    /** The review after a decision on an answer. */
    reviewed: [review: Review];
    /** The last open stop of `order` was decided, and the panel has closed. */
    finished: [];
}>();

const { t } = useI18n();
const toast = useToast();
const format = useFormat();

const sheetId = computed<number | undefined>(() =>
    typeof stop.value === "number" ? stop.value : undefined,
);
const detail = useResource<AnswerDetail | null>(() =>
    sheetId.value === undefined ? Promise.resolve(null) : fetchAnswerDetail(sheetId.value),
);
/** The form for "Grade again" (with the note to send along) is open. */
const editingNote = ref<boolean>(false);
watch(sheetId, () => {
    detail.data.value = undefined; // not the last answer meanwhile
    editingNote.value = false;
    void detail.reload();
});

const { sending, gradeAgain, removeNote, follow } = useRegrades(
    (found) => {
        if (found.answer.sheet_id === sheetId.value) {
            detail.data.value = found;
        }
    },
    () => {
        emit("changed");
    },
);
watch(detail.data, (found) => {
    if (found) {
        follow(found);
    }
});
/** Blank answers aren't sent to the AI. */
const canRegrade = computed<boolean>(
    () =>
        detail.data.value != null &&
        detail.data.value.answer.state !== "blank" &&
        !isRegrading(detail.data.value),
);

async function send(shown: AnswerDetail, note: string): Promise<void> {
    const sent: boolean = await gradeAgain(shown, note);
    if (sent && shown.answer.sheet_id === sheetId.value) {
        editingNote.value = false;
    }
}

const review = useReviewing({
    reviewing: () => props.reviewing,
    stop: () => stop.value,
    order: () => props.order,
    detail: detail.data,
    show: (next) => {
        stop.value = next;
        void nextTick(focusPanel);
    },
    reload: () => void detail.reload(),
    reviewed: (found) => {
        emit("reviewed", found);
    },
    changed: () => {
        emit("changed");
    },
    told: {
        regrading: ({ label }) => {
            toast.add({
                title: t("observationActions.regrading", { label }),
                description: t("observationActions.goOn"),
                icon: "i-lucide-refresh-cw",
            });
        },
        points: (n) => {
            toast.add({
                title: t("observationActions.given", { n }, n),
                color: "success",
                icon: "i-lucide-check",
            });
        },
    },
    finished: () => {
        emit("finished");
    },
});
const { form, exerciseShown } = review;
/** The answer's grade was replaced meanwhile (its exercise was graded again): show the new one. */
watch(
    () => review.item.value?.grade_id,
    (id) => {
        const shown: number | undefined = detail.data.value?.grade?.id;
        if (id !== undefined && shown !== undefined && id !== shown) {
            void detail.reload();
        }
    },
);

/** The exercise with its sample solution: a column of its own where there's room (shown unless
 * hidden, remembered), else above the answer, once asked for. */
const wide = useMediaQuery("(min-width: 80rem)");
const asideColumn = useLocalStorage<boolean>("trace-exercise-aside", true);
const asideAbove = ref<boolean>(false);
const aside = computed<boolean>({
    get: () => (wide.value ? asideColumn.value : asideAbove.value),
    set: (value) => {
        if (wide.value) {
            asideColumn.value = value;
        } else {
            asideAbove.value = value;
        }
    },
});
/** Keeps the last one while the next answer loads, usually to the same exercise. */
const exerciseId = ref<number>();
watch(
    () => exerciseShown.value?.exercise.exercise_id ?? detail.data.value?.exercise_id,
    (id) => {
        exerciseId.value = id ?? exerciseId.value;
    },
    { immediate: true },
);

/** The keys belong to the panel, not to the button clicked last. */
const top = useTemplateRef<HTMLElement>("top");
function focusPanel(): void {
    top.value?.focus({ preventScroll: true });
}
function focusOnOpen(event: Event): void {
    event.preventDefault(); // else the first button gets the focus, and Enter presses it
    focusPanel();
}

/** Own points are for an answer, the other two are about an observation. */
function openForm(which: OpenForm): void {
    const possible: boolean =
        which === "own"
            ? detail.data.value?.grade != null
            : exerciseShown.value !== undefined && review.observation.value !== undefined;
    if (props.reviewing && possible && !review.busy.value) {
        editingNote.value = false;
        form.value = which;
    }
}

function closeForm(): void {
    form.value = undefined;
    focusPanel();
}

function doMain(): void {
    switch (review.main.value) {
        case "approve":
            void review.approve();
            break;
        case "own":
            openForm("own");
            break;
        case "seen":
            if (review.observation.value) {
                void review.see(review.observation.value.id, true);
            }
            break;
        case "blank":
            void review.confirmBlank();
            break;
        case "next":
            review.next();
            break;
        case undefined:
            break;
    }
}

const open = computed<boolean>({
    get: () => stop.value !== undefined,
    set: (value) => {
        if (!value) {
            stop.value = undefined;
        }
    },
});

const index = computed<number>(() =>
    stop.value === undefined ? -1 : props.order.indexOf(stop.value),
);

function go(step: number, event?: MouseEvent): void {
    // An answer opened from an exercise's observations or blank ones: both lead back there.
    const next: Stop | undefined = review.cameFrom.value ?? props.order[index.value + step];
    if (next !== undefined && form.value === undefined) {
        review.leave(next);
    }
    if (event && event.detail > 0) {
        focusPanel(); // clicked, not pressed with the keyboard
    }
}

function isOn(event: KeyboardEvent, selector: string): boolean {
    return event.target instanceof HTMLElement && event.target.matches(selector);
}

useEventListener(document, "keydown", (event: KeyboardEvent) => {
    if (open.value && (form.value ? formKey(event) : panelKey(event))) {
        event.preventDefault();
    }
});

/** Keys while a form is open; everything else is typing. Whether it was one. */
function formKey(event: KeyboardEvent): boolean {
    if (event.key === "Escape") {
        closeForm();
        return true;
    }
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.repeat) {
        const shown = document.getElementById(FORM_ID);
        if (shown instanceof HTMLFormElement) {
            shown.requestSubmit();
        }
        return true;
    }
    return false;
}

/** Whether it was one of the panel's keys. In a text field they are just typed. */
function panelKey(event: KeyboardEvent): boolean {
    if (event.metaKey || event.ctrlKey || event.altKey || isOn(event, "input, textarea")) {
        return false;
    }
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        go(event.key === "ArrowLeft" ? -1 : 1);
        return true;
    }
    if (event.key.toLowerCase() === "s" && !event.repeat) {
        aside.value = !aside.value;
        return true;
    }
    if (!props.reviewing || editingNote.value || event.repeat) {
        return false;
    }
    switch (event.key.toLowerCase()) {
        case "enter":
            if (isOn(event, "button, a")) {
                return false; // presses that button
            }
            doMain();
            return true;
        case "e":
            openForm("own");
            return true;
        case "g":
            openForm("regrade");
            return true;
        case "p":
            openForm("points");
            return true;
        case "z":
            void review.takeBack();
            return true;
        default:
            return false;
    }
}

const answer = computed<AnswerResult | undefined>(() => detail.data.value?.answer);
const total = computed<number | null | undefined>(() => answer.value?.points);
/** On the badge: whose result it is, or what's open about it. */
const stateLabel = computed<string>(() => {
    const shown: AnswerResult | undefined = answer.value;
    if (!shown) {
        return "";
    }
    if (shown.own) {
        return t("review.yourPoints");
    }
    return shown.state === "graded" && shown.flags.length > 0
        ? t("grading.counts.flagged")
        : t(STATE_KEYS[shown.state]);
});

const title = computed<string>(() => {
    const shown = exerciseShown.value;
    if (shown) {
        const { label } = shown.exercise;
        return shown.kind === "blank"
            ? t("review.blankTitle", { label, n: shown.blank.length }, shown.blank.length)
            : t("review.observationsTitle", { label });
    }
    return detail.data.value
        ? t("results.answerTitle", {
              copy: detail.data.value.answer.copy_number,
              label: detail.data.value.label,
          })
        : t("results.loading");
});

/** The pseudonym, and the name too when names are shown; the exercise's title. */
const whoseLine = computed<string>(() => {
    const shown: AnswerResult | undefined = answer.value;
    if (!shown) {
        return exerciseShown.value?.exercise.title ?? "";
    }
    return showNames.value && shown.student
        ? `${shown.student.last_name} ${shown.student.first_name} · ${shown.pseudonym}`
        : shown.pseudonym;
});

const STATE_KEYS = {
    graded: "results.state.graded",
    blank: "results.state.blank",
    failed: "results.state.failed",
    stale: "results.state.stale",
    open: "results.state.open",
} as const;
</script>

<template>
    <USlideover
        v-model:open="open"
        :title="title"
        :description="whoseLine"
        :dismissible="form === undefined"
        :content="{ onOpenAutoFocus: focusOnOpen }"
        :ui="{
            content: aside && wide ? 'sm:max-w-[min(120rem,calc(100vw-3rem))]' : 'sm:max-w-6xl',
            body: 'scrollbar-none',
            wrapper: 'min-w-0 flex-1',
            close: 'static',
        }"
    >
        <template #actions>
            <!-- Away from the title; a thin line apart from the close button, which sits in
                 the header's row (not pinned to its corner) so all three line up. -->
            <div class="ms-6 me-1.5 flex shrink-0 items-center gap-1 border-e border-default pe-3">
                <UButton
                    v-if="review.cameFrom.value !== undefined"
                    icon="i-lucide-undo-2"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :label="t('review.back')"
                    :disabled="form !== undefined"
                    data-back
                    @click="(event: MouseEvent) => go(-1, event)"
                />
                <UButton
                    icon="i-lucide-book-open"
                    :color="aside ? 'primary' : 'neutral'"
                    :variant="aside ? 'soft' : 'ghost'"
                    size="sm"
                    :label="t('results.exerciseAside')"
                    :aria-pressed="aside"
                    class="me-3"
                    data-toggle-aside
                    @click="aside = !aside"
                >
                    <template #trailing><UKbd value="S" size="sm" /></template>
                </UButton>
                <span v-if="index >= 0" class="me-2 text-sm text-muted tabular-nums">{{
                    t("results.position", { n: index + 1, of: order.length })
                }}</span>
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index <= 0 || form !== undefined"
                    :aria-label="t('results.previous')"
                    data-previous
                    @click="(event: MouseEvent) => go(-1, event)"
                />
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index < 0 || index >= order.length - 1 || form !== undefined"
                    :aria-label="t('results.next')"
                    data-next
                    @click="(event: MouseEvent) => go(1, event)"
                />
            </div>
        </template>
        <template #body>
            <div ref="top" tabindex="-1" class="outline-none" />
            <div
                class="grid items-start gap-6"
                :class="{ 'grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]': aside && wide }"
            >
                <ExerciseAside
                    v-if="aside && exerciseId !== undefined"
                    :exercise-id="exerciseId"
                    :class="
                        wide
                            ? 'sticky top-0 scrollbar-none max-h-[calc(100dvh-12rem)] overflow-y-auto border-e border-default py-px ps-px pe-6'
                            : 'border-b border-default pb-6'
                    "
                />
                <div class="min-w-0">
                    <template v-if="exerciseShown">
                        <ReviewObservations
                            v-if="exerciseShown.kind === 'observations'"
                            :exercise="exerciseShown.exercise"
                            :open="review.observation.value"
                            :form="form"
                            :busy="review.busy.value"
                            @unfold="review.unfold"
                            @open-answer="review.openFrom"
                            @seen="(id, seen) => void review.see(id, seen)"
                            @regrade="(input) => void review.gradeAgain(input)"
                            @points="(input) => void review.givePoints(input)"
                        />
                        <div v-else class="flex flex-col gap-4" data-review-blank>
                            <p class="text-sm text-muted">{{ t("review.blankHint") }}</p>
                            <AnswerThumbs
                                :answers="exerciseShown.blank.map((a) => a.answer)"
                                :label="exerciseShown.exercise.label"
                                @open="review.openFrom"
                            />
                        </div>
                    </template>
                    <UAlert
                        v-else-if="detail.error.value"
                        color="error"
                        variant="subtle"
                        icon="i-lucide-circle-alert"
                        :title="errorMessage(detail.error.value)"
                    />
                    <div v-else-if="!detail.data.value" class="grid gap-6 lg:grid-cols-2">
                        <USkeleton class="aspect-[4/3] w-full" />
                        <div class="flex flex-col gap-3">
                            <USkeleton class="h-8 w-32" />
                            <USkeleton class="h-24 w-full" />
                        </div>
                    </div>
                    <div v-else class="grid items-start gap-6 lg:grid-cols-2" data-answer-detail>
                        <!-- Wide: the picture stays in view while the result scrolls. -->
                        <!-- Narrow: the result first, the (often page-sized) picture below it. -->
                        <AnswerPictures
                            class="order-2 lg:sticky lg:top-0 lg:order-1"
                            :answer="detail.data.value.answer"
                            :label="detail.data.value.label"
                        />

                        <div class="order-1 flex min-w-0 flex-col gap-6 lg:order-2">
                            <div class="flex flex-wrap items-center gap-3">
                                <p
                                    v-if="total != null"
                                    class="text-3xl font-semibold text-highlighted tabular-nums"
                                    data-total
                                >
                                    {{
                                        t("results.points", {
                                            points: format.points(total),
                                            max: format.points(detail.data.value.max_points),
                                        })
                                    }}
                                </p>
                                <UBadge
                                    v-if="answer"
                                    :color="resultLook(answer).color"
                                    :icon="resultLook(answer).icon"
                                    variant="subtle"
                                    :label="stateLabel"
                                    data-state-badge
                                />
                                <UButton
                                    v-if="canRegrade && !editingNote && form === undefined"
                                    class="ms-auto"
                                    size="sm"
                                    color="neutral"
                                    variant="outline"
                                    icon="i-lucide-refresh-cw"
                                    :label="t('notes.gradeAgain')"
                                    data-grade-again
                                    @click="editingNote = true"
                                />
                            </div>

                            <TeacherNote
                                v-model:editing="editingNote"
                                :detail="detail.data.value"
                                :sending="sending"
                                @send="(note) => detail.data.value && send(detail.data.value, note)"
                                @remove="detail.data.value && removeNote(detail.data.value)"
                            />

                            <UAlert
                                v-if="answer?.state === 'stale' && !answer.own"
                                color="neutral"
                                variant="subtle"
                                icon="i-lucide-history"
                                :title="
                                    t('results.stale', {
                                        version: detail.data.value.grade?.rubric_version ?? 1,
                                    })
                                "
                                data-stale
                            />
                            <p v-if="!detail.data.value.grade" class="text-muted" data-not-graded>
                                {{ t("results.notGradedYet") }}
                            </p>

                            <AnswerGrade
                                :detail="detail.data.value"
                                :editing="form === 'own'"
                                @save="(own) => void review.saveOwn(own)"
                            />

                            <ExampleGrade
                                v-if="detail.data.value.example"
                                :key="`example-${detail.data.value.answer.sheet_id}`"
                                :example="detail.data.value.example"
                                :max-points="detail.data.value.max_points"
                            />
                            <AnswerCalls
                                v-if="detail.data.value.calls.length > 0"
                                :calls="detail.data.value.calls"
                            />
                        </div>
                    </div>
                </div>
            </div>
        </template>
        <template v-if="reviewing && (detail.data.value || exerciseShown)" #footer>
            <ReviewBar
                :detail="detail.data.value ?? undefined"
                :item="review.item.value"
                :main="review.main.value"
                :blank="review.openBlank.value.length"
                :observing="review.observation.value !== undefined"
                :form="form"
                :busy="review.busy.value"
                :can-take-back="review.canTakeBack.value"
                :go-on="reviewing.goOn"
                @main="doMain"
                @open="openForm"
                @take-back="void review.takeBack()"
                @cancel="closeForm"
            />
        </template>
    </USlideover>
</template>
