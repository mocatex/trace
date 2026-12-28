<script setup lang="ts">
/**
 * One answer's result in full, in a side panel over the results: the picture as the AI got it
 * beside what the AI made of it (transcription, points per criterion with comments, feedback
 * to the student, flags, consistency warnings), and, folded, the AI calls behind it. ← and →
 * go through the answers in the order the grid shows them. "Grade again" sends the answer to
 * the AI once more, with an optional note from the teacher that stays with the answer; `changed`
 * once that grade is in, also if another answer is shown by then. The review (M11) adds Approve and Override.
 */
import { useEventListener } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchAnswerDetail, type AnswerDetail, type AnswerResult } from "@/api/grading";
import AnswerCalls from "@/components/answer/AnswerCalls.vue";
import CriterionPoints from "@/components/answer/CriterionPoints.vue";
import ExampleGrade from "@/components/answer/ExampleGrade.vue";
import TeacherNote from "@/components/answer/TeacherNote.vue";
import InfoTip from "@/components/InfoTip.vue";
import { useFormat } from "@/composables/useFormat";
import { isRegrading, useRegrades } from "@/composables/useRegrades";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { resultLook, showNames } from "@/results";

const props = defineProps<{
    /** The answers in the grid's order, for ← and →. */
    order: number[];
}>();
/** The answer shown; undefined: the panel is closed. */
const sheetId = defineModel<number | undefined>("sheetId");
const emit = defineEmits<{
    /** An answer was graded again (or its note changed): results shown elsewhere load again. */
    changed: [];
}>();

const { t } = useI18n();
const format = useFormat();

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

const open = computed<boolean>({
    get: () => sheetId.value !== undefined,
    set: (value) => {
        if (!value) {
            sheetId.value = undefined;
        }
    },
});

const index = computed<number>(() =>
    sheetId.value === undefined ? -1 : props.order.indexOf(sheetId.value),
);

function go(step: number): void {
    const next: number | undefined = props.order[index.value + step];
    if (next !== undefined) {
        sheetId.value = next;
    }
}

/** In a text field, ← and → move the cursor. */
function isTyping(event: KeyboardEvent): boolean {
    return event.target instanceof HTMLElement && event.target.matches("input, textarea");
}

useEventListener(document, "keydown", (event: KeyboardEvent) => {
    if (!open.value || event.metaKey || event.ctrlKey || event.altKey || isTyping(event)) {
        return;
    }
    if (event.key === "ArrowLeft") {
        go(-1);
    } else if (event.key === "ArrowRight") {
        go(1);
    } else {
        return;
    }
    event.preventDefault();
});

const answer = computed<AnswerResult | undefined>(() => detail.data.value?.answer);
const total = computed<number | null | undefined>(() => detail.data.value?.grade?.points);

const title = computed<string>(() =>
    detail.data.value
        ? t("results.answerTitle", {
              copy: detail.data.value.answer.copy_number,
              label: detail.data.value.label,
          })
        : t("results.loading"),
);

/** The pseudonym, and the name too when names are shown. */
const whoseLine = computed<string>(() => {
    const shown: AnswerResult | undefined = answer.value;
    if (!shown) {
        return "";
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

/** A consistency warning: what the cohort pass found, and the other answers it compared. */
function warningText(warning: AnswerDetail["warnings"][number]): string {
    const others: string[] = warning.pseudonyms.filter((p) => p !== answer.value?.pseudonym);
    return others.length > 0
        ? `${warning.description} ${t("cohort.comparedWith", { pseudonyms: others.join(", ") })}`
        : warning.description;
}

/** The AI's flags and TRACE's own. */
const FLAG_TYPES: readonly string[] = [
    "unreadable",
    "ambiguous",
    "off_rubric",
    "blank",
    "invalid_output",
    "partial",
];

/** "Hard to read", …; an unknown kind by its name. */
function flagLabel(type: string): string {
    return FLAG_TYPES.includes(type) ? t(`results.flags.${type}`) : type;
}
</script>

<template>
    <USlideover
        v-model:open="open"
        :title="title"
        :description="whoseLine"
        :ui="{ content: 'sm:max-w-6xl', wrapper: 'min-w-0 flex-1', close: 'static' }"
    >
        <template #actions>
            <!-- Away from the title; a thin line apart from the close button, which sits in
                 the header's row (not pinned to its corner) so all three line up. -->
            <div class="ms-6 me-1.5 flex shrink-0 items-center gap-1 border-e border-default pe-3">
                <span v-if="index >= 0" class="me-2 text-sm text-muted tabular-nums">{{
                    t("results.position", { n: index + 1, of: order.length })
                }}</span>
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index <= 0"
                    :aria-label="t('results.previous')"
                    data-previous
                    @click="go(-1)"
                />
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index < 0 || index >= order.length - 1"
                    :aria-label="t('results.next')"
                    data-next
                    @click="go(1)"
                />
            </div>
        </template>
        <template #body>
            <UAlert
                v-if="detail.error.value"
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
                <div class="order-2 flex flex-col gap-3 lg:sticky lg:top-0 lg:order-1">
                    <template v-for="(part, i) in detail.data.value.answer.parts" :key="i">
                        <span
                            v-if="detail.data.value.answer.parts.length > 1"
                            class="text-xs text-muted"
                            >{{ t("regions.aiView.part", { n: i + 1, page: part.page }) }}</span
                        >
                        <img
                            v-if="part.picture_url"
                            :src="part.picture_url"
                            class="block w-full rounded-sm bg-white ring-1 ring-default"
                            :alt="
                                t('regions.check.alt', {
                                    copy: detail.data.value.answer.copy_number,
                                    label: detail.data.value.label,
                                    n: i + 1,
                                })
                            "
                        />
                        <UBadge
                            v-else
                            color="error"
                            variant="subtle"
                            icon="i-lucide-file-x"
                            class="self-start"
                            :label="t('regions.check.pageMissing', { page: part.page })"
                        />
                    </template>
                </div>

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
                            :label="
                                answer.state === 'graded' && answer.flags.length > 0
                                    ? t('grading.counts.flagged')
                                    : t(STATE_KEYS[answer.state])
                            "
                            data-state-badge
                        />
                        <UButton
                            v-if="canRegrade && !editingNote"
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
                        v-if="answer?.state === 'stale'"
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

                    <template v-if="detail.data.value.grade">
                        <div
                            v-if="detail.data.value.grade.flags.length > 0"
                            class="flex flex-col gap-2"
                        >
                            <UAlert
                                v-for="(flag, i) in detail.data.value.grade.flags"
                                :key="i"
                                color="warning"
                                variant="subtle"
                                icon="i-lucide-flag"
                                :title="flagLabel(flag.type)"
                                :description="
                                    [flag.reason, flag.region_hint].filter(Boolean).join(' · ') ||
                                    undefined
                                "
                                data-flag
                            />
                        </div>

                        <UAlert
                            v-for="warning in detail.data.value.warnings"
                            :key="warning.id"
                            color="warning"
                            variant="subtle"
                            icon="i-lucide-scale"
                            :title="t('cohort.checkConsistency')"
                            :description="warningText(warning)"
                            data-warning
                        />

                        <section
                            v-if="detail.data.value.grade.transcription"
                            class="flex flex-col gap-2"
                        >
                            <h3 class="flex items-center gap-1.5 font-semibold text-highlighted">
                                {{ t("results.transcription") }}
                                <InfoTip :text="t('results.transcriptionHint')" />
                            </h3>
                            <pre
                                class="overflow-x-auto rounded-lg bg-elevated p-3 font-mono text-sm whitespace-pre-wrap text-highlighted"
                                data-transcription
                                >{{ detail.data.value.grade.transcription }}</pre>
                        </section>

                        <section
                            v-if="detail.data.value.grade.breakdown.length > 0"
                            class="flex flex-col gap-2"
                        >
                            <h3 class="font-semibold text-highlighted">
                                {{ t("results.breakdown") }}
                                <span
                                    v-if="detail.data.value.grade.rubric_version"
                                    class="font-normal text-muted"
                                >
                                    ·
                                    {{
                                        t("results.rubricVersion", {
                                            n: detail.data.value.grade.rubric_version,
                                        })
                                    }}
                                </span>
                            </h3>
                            <CriterionPoints :items="detail.data.value.grade.breakdown" />
                        </section>

                        <section
                            v-if="detail.data.value.grade.feedback"
                            class="flex flex-col gap-2"
                        >
                            <h3 class="flex items-center gap-1.5 font-semibold text-highlighted">
                                {{ t("results.feedback") }}
                                <InfoTip :text="t('results.feedbackHint')" />
                            </h3>
                            <p
                                class="rounded-lg p-3 text-sm whitespace-pre-wrap text-highlighted ring-1 ring-default"
                                data-feedback
                            >
                                {{ detail.data.value.grade.feedback }}
                            </p>
                        </section>
                    </template>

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
        </template>
    </USlideover>
</template>
