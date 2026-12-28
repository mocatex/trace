<script setup lang="ts">
/**
 * One answer's result in full, in a side panel over the results: the picture as the AI got it
 * beside what the AI made of it (transcription, points per criterion with comments, feedback
 * to the student, flags, consistency warnings), and, folded, the AI calls behind it. ← and →
 * go through the answers in the order the grid shows them. "Grade again" sends the answer to
 * the AI once more, with an optional note from the teacher that stays with the answer; `changed`
 * once that grade is in. The review (M11) adds Approve and Override.
 */
import { useToast } from "@nuxt/ui/composables";
import { useEventListener } from "@vueuse/core";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import {
    fetchAnswerDetail,
    regradeAnswer,
    saveNote,
    type AnswerCall,
    type AnswerDetail,
    type AnswerResult,
} from "@/api/grading";
import InfoTip from "@/components/InfoTip.vue";
import InlineCode from "@/components/InlineCode.vue";
import { useFormat } from "@/composables/useFormat";
import { POLL_MS } from "@/composables/useJob";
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
const toast = useToast();

const detail = useResource<AnswerDetail | null>(() =>
    sheetId.value === undefined ? Promise.resolve(null) : fetchAnswerDetail(sheetId.value),
);
watch(sheetId, () => {
    detail.data.value = undefined; // not the last answer meanwhile
    noteFormOpen.value = false;
    void detail.reload();
});

// ---- Grade again, with the teacher's note ----

/** The form for "Grade again" (with the note to send along) is open. */
const noteFormOpen = ref<boolean>(false);
const noteText = ref<string>("");
const sending = ref<boolean>(false);
/** Blank answers aren't sent to the AI. */
const canRegrade = computed<boolean>(
    () => detail.data.value != null && detail.data.value.answer.state !== "blank",
);
const regrading = computed<boolean>(() => detail.data.value?.regrading != null);

function openNoteForm(): void {
    noteText.value = detail.data.value?.note ?? "";
    noteFormOpen.value = true;
}

function fail(error: unknown): void {
    toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
}

/** Saves the note if it changed, then sends the answer to the AI again. */
async function gradeAgain(): Promise<void> {
    const id: number | undefined = sheetId.value;
    if (id === undefined || sending.value) {
        return;
    }
    sending.value = true;
    try {
        if (noteText.value.trim() !== (detail.data.value?.note ?? "")) {
            detail.data.value = await saveNote(id, noteText.value);
            emit("changed");
        }
        detail.data.value = await regradeAnswer(id);
        noteFormOpen.value = false;
    } catch (error: unknown) {
        fail(error);
    } finally {
        sending.value = false;
    }
}

/** The note goes: the answer's grade is out of date until it's graded again. */
async function removeNote(): Promise<void> {
    const id: number | undefined = sheetId.value;
    if (id === undefined || sending.value) {
        return;
    }
    sending.value = true;
    try {
        detail.data.value = await saveNote(id, "");
        emit("changed");
    } catch (error: unknown) {
        fail(error);
    } finally {
        sending.value = false;
    }
}

// While the answer is graded again, its result follows; once in, the grid loads again.
let timer: ReturnType<typeof setTimeout> | undefined;
watch(regrading, (now, before) => {
    clearTimeout(timer);
    if (now) {
        timer = setTimeout(() => void detail.reload(), POLL_MS);
    } else if (before) {
        emit("changed");
    }
});
watch(
    () => detail.data.value,
    () => {
        if (regrading.value) {
            clearTimeout(timer);
            timer = setTimeout(() => void detail.reload(), POLL_MS);
        }
    },
);
onBeforeUnmount(() => {
    clearTimeout(timer);
});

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

useEventListener(document, "keydown", (event: KeyboardEvent) => {
    if (!open.value || event.metaKey || event.ctrlKey || event.altKey) {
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

/** Calls shown with their raw answer. */
const rawShown = ref<Set<number>>(new Set());
function toggleRaw(id: number): void {
    const next = new Set(rawShown.value);
    if (next.has(id)) {
        next.delete(id);
    } else {
        next.add(id);
    }
    rawShown.value = next;
}

const callsOpen = ref<boolean>(false);
/** The teacher's own grade of a calibration example: folded at first. */
const exampleOpen = ref<boolean>(false);

function callColor(call: AnswerCall): "success" | "warning" | "error" {
    return call.status === "ok" ? "success" : call.status === "invalid" ? "warning" : "error";
}

/** The raw answer laid out, when it's JSON (as from every grader so far). */
function raw(text: string): string {
    try {
        return JSON.stringify(JSON.parse(text), null, 2);
    } catch {
        return text;
    }
}

function seconds(ms: number): string {
    return format.points(Math.round(ms / 100) / 10);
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
                            v-if="canRegrade && !noteFormOpen && !regrading"
                            class="ms-auto"
                            size="sm"
                            color="neutral"
                            variant="outline"
                            icon="i-lucide-refresh-cw"
                            :label="t('notes.gradeAgain')"
                            data-grade-again
                            @click="openNoteForm"
                        />
                    </div>

                    <p
                        v-if="regrading"
                        class="flex items-center gap-2 text-sm text-muted"
                        data-regrading
                    >
                        <UIcon name="i-lucide-loader-circle" class="size-4 animate-spin" />
                        {{ t("notes.regrading") }}
                    </p>

                    <form
                        v-if="noteFormOpen"
                        class="flex flex-col gap-3 rounded-lg p-3 ring-1 ring-default"
                        data-note-form
                        @submit.prevent="gradeAgain"
                    >
                        <UFormField
                            :label="t('notes.label')"
                            :hint="t('common.optional')"
                            :help="t('notes.help')"
                        >
                            <UTextarea
                                v-model="noteText"
                                :rows="3"
                                :maxlength="2000"
                                autofocus
                                :placeholder="t('notes.placeholder')"
                                class="w-full"
                                data-note-text
                            />
                        </UFormField>
                        <div class="flex justify-end gap-2">
                            <UButton
                                color="neutral"
                                variant="ghost"
                                :label="t('common.cancel')"
                                @click="noteFormOpen = false"
                            />
                            <UButton
                                type="submit"
                                icon="i-lucide-refresh-cw"
                                :label="t('notes.gradeAgain')"
                                :loading="sending"
                                data-send-again
                            />
                        </div>
                    </form>
                    <div
                        v-else-if="detail.data.value.note"
                        class="flex flex-col gap-1 rounded-lg bg-elevated/50 p-3 text-sm"
                        data-note
                    >
                        <div class="flex items-center gap-2">
                            <UIcon name="i-lucide-message-square-text" class="size-4 text-muted" />
                            <span class="font-medium text-highlighted">{{ t("notes.yours") }}</span>
                            <InfoTip :text="t('notes.info')" />
                            <UButton
                                class="ms-auto"
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                icon="i-lucide-pencil"
                                :label="t('common.edit')"
                                :disabled="sending || regrading"
                                @click="openNoteForm"
                            />
                            <UButton
                                size="xs"
                                color="neutral"
                                variant="ghost"
                                icon="i-lucide-x"
                                :label="t('notes.remove')"
                                :disabled="sending || regrading"
                                data-remove-note
                                @click="removeNote"
                            />
                        </div>
                        <p class="whitespace-pre-wrap">{{ detail.data.value.note }}</p>
                        <p class="text-xs text-muted" data-note-used>
                            {{
                                detail.data.value.grade?.teacher_context === detail.data.value.note
                                    ? t("notes.used")
                                    : t("notes.notUsed")
                            }}
                        </p>
                    </div>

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
                            <ul
                                class="divide-y divide-default overflow-hidden rounded-lg ring-1 ring-default"
                            >
                                <li
                                    v-for="item in detail.data.value.grade.breakdown"
                                    :key="item.criterion_id"
                                    class="flex items-start gap-4 p-3"
                                    data-criterion
                                >
                                    <div class="flex min-w-0 flex-1 flex-col gap-1">
                                        <InlineCode
                                            class="text-sm font-medium text-highlighted"
                                            :text="item.description || item.criterion_id"
                                        />
                                        <span v-if="item.comment" class="text-sm text-muted">{{
                                            item.comment
                                        }}</span>
                                    </div>
                                    <span
                                        class="shrink-0 text-sm font-semibold tabular-nums"
                                        :class="
                                            item.max_points !== null &&
                                            item.points < item.max_points
                                                ? 'text-warning'
                                                : 'text-highlighted'
                                        "
                                        >{{
                                            item.max_points === null
                                                ? format.points(item.points)
                                                : t("results.points", {
                                                      points: format.points(item.points),
                                                      max: format.points(item.max_points),
                                                  })
                                        }}</span
                                    >
                                </li>
                            </ul>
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

                    <section
                        v-if="detail.data.value.example"
                        class="rounded-lg ring-1 ring-default"
                        data-example
                    >
                        <UCollapsible v-model:open="exampleOpen">
                            <button
                                type="button"
                                class="flex w-full items-center gap-2 p-3 text-start text-sm font-medium text-highlighted"
                                data-example-toggle
                            >
                                <UIcon name="i-lucide-graduation-cap" class="size-4 text-muted" />
                                {{ t("calibration.panelTitle") }}
                                <span
                                    v-if="detail.data.value.example.points !== null"
                                    class="font-normal text-muted tabular-nums"
                                >
                                    ·
                                    {{
                                        t("results.points", {
                                            points: format.points(detail.data.value.example.points),
                                            max: format.points(detail.data.value.max_points),
                                        })
                                    }}
                                </span>
                                <InfoTip :text="t('calibration.panelNote')" />
                                <UIcon
                                    name="i-lucide-chevron-down"
                                    class="ms-auto size-4 text-muted transition"
                                    :class="{ 'rotate-180': exampleOpen }"
                                />
                            </button>
                            <template #content>
                                <div class="flex flex-col gap-2 border-t border-default p-3">
                                    <ul
                                        v-if="detail.data.value.example.breakdown.length > 0"
                                        class="divide-y divide-default overflow-hidden rounded-lg ring-1 ring-default"
                                    >
                                        <li
                                            v-for="item in detail.data.value.example.breakdown"
                                            :key="item.criterion_id"
                                            class="flex items-start gap-4 p-3"
                                            data-criterion
                                        >
                                            <InlineCode
                                                class="min-w-0 flex-1 text-sm font-medium text-highlighted"
                                                :text="item.description || item.criterion_id"
                                            />
                                            <span
                                                class="shrink-0 text-sm font-semibold tabular-nums"
                                                >{{
                                                    item.max_points === null
                                                        ? format.points(item.points)
                                                        : t("results.points", {
                                                              points: format.points(item.points),
                                                              max: format.points(item.max_points),
                                                          })
                                                }}</span
                                            >
                                        </li>
                                    </ul>
                                    <p
                                        v-if="detail.data.value.example.comment"
                                        class="text-sm text-muted"
                                    >
                                        {{ detail.data.value.example.comment }}
                                    </p>
                                </div>
                            </template>
                        </UCollapsible>
                    </section>

                    <section
                        v-if="detail.data.value.calls.length > 0"
                        class="rounded-lg ring-1 ring-default"
                        data-calls
                    >
                        <UCollapsible v-model:open="callsOpen">
                            <button
                                type="button"
                                class="flex w-full items-center gap-2 p-3 text-start text-sm font-medium text-highlighted"
                                data-calls-toggle
                            >
                                <UIcon name="i-lucide-cpu" class="size-4 text-muted" />
                                {{
                                    t("results.calls.title", { n: detail.data.value.calls.length })
                                }}
                                <UIcon
                                    name="i-lucide-chevron-down"
                                    class="ms-auto size-4 text-muted transition"
                                    :class="{ 'rotate-180': callsOpen }"
                                />
                            </button>
                            <template #content>
                                <ul class="flex flex-col gap-3 border-t border-default p-3">
                                    <li
                                        v-for="call in detail.data.value.calls"
                                        :key="call.id"
                                        class="flex flex-col gap-1.5 text-sm"
                                        data-call
                                    >
                                        <div class="flex flex-wrap items-center gap-2">
                                            <span class="font-medium text-highlighted">{{
                                                t("results.calls.attempt", { n: call.attempt })
                                            }}</span>
                                            <UBadge
                                                :color="callColor(call)"
                                                variant="subtle"
                                                size="sm"
                                                :label="t(`results.calls.status.${call.status}`)"
                                            />
                                            <UBadge
                                                v-if="call.of_grade"
                                                color="neutral"
                                                variant="outline"
                                                size="sm"
                                                :label="t('results.calls.ofGrade')"
                                            />
                                            <span class="text-muted">{{
                                                format.moment(call.created_at)
                                            }}</span>
                                        </div>
                                        <p class="text-muted">
                                            {{
                                                [
                                                    call.model ?? call.backend,
                                                    call.prompt_version,
                                                ].join(" · ")
                                            }}
                                            <template v-if="call.input_tokens !== null">
                                                ·
                                                {{
                                                    t("results.calls.tokens", {
                                                        input: call.input_tokens,
                                                        output: call.output_tokens ?? 0,
                                                    })
                                                }}
                                            </template>
                                            <template v-if="call.duration_ms !== null">
                                                ·
                                                {{
                                                    t("results.calls.seconds", {
                                                        s: seconds(call.duration_ms),
                                                    })
                                                }}
                                            </template>
                                        </p>
                                        <p v-if="call.error" class="text-warning">
                                            {{ call.error }}
                                        </p>
                                        <div v-if="call.response_raw">
                                            <UButton
                                                :label="
                                                    rawShown.has(call.id)
                                                        ? t('results.calls.hideRaw')
                                                        : t('results.calls.showRaw')
                                                "
                                                color="neutral"
                                                variant="link"
                                                size="sm"
                                                class="px-0"
                                                data-raw-toggle
                                                @click="toggleRaw(call.id)"
                                            />
                                            <pre
                                                v-if="rawShown.has(call.id)"
                                                class="mt-1 max-h-80 overflow-auto rounded-lg bg-elevated p-3 font-mono text-xs whitespace-pre-wrap"
                                                data-raw
                                                >{{ raw(call.response_raw) }}</pre>
                                        </div>
                                    </li>
                                </ul>
                            </template>
                        </UCollapsible>
                    </section>
                </div>
            </div>
        </template>
    </USlideover>
</template>
