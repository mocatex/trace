<script setup lang="ts">
/**
 * The teacher's own points for an answer: points and comment per criterion and the feedback,
 * filled in with what counts now (the teacher's earlier points, else the AI's; empty where the
 * AI has none). Changing the AI's points needs a reason, one click. For a contested answer
 * (`reply`) it starts empty, and the feedback is the answer to the student, which is required. The
 * buttons are in the panel's action bar (`FORM_ID`).
 */
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import type { OverrideReason, OwnGrade } from "@/api/review";
import InfoTip from "@/components/InfoTip.vue";
import InlineCode from "@/components/InlineCode.vue";
import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";
import { OVERRIDE_REASONS } from "@/review";

import { FORM_ID } from "./panelForm";

type Own = NonNullable<AnswerDetail["own_grade"]>;
type OwnCriterion = Pick<Own["breakdown"][number], "criterion_id" | "points" | "comment">;

const props = defineProps<{
    detail: Pick<AnswerDetail, "grade" | "criteria" | "max_points" | "point_step"> & {
        own_grade:
            | (Pick<Own, "feedback" | "reason" | "note"> & { breakdown: OwnCriterion[] })
            | null;
    };
    reply?: boolean;
}>();
const emit = defineEmits<{ save: [own: OwnGrade]; edited: [] }>();

const { t } = useI18n();
const format = useFormat();

interface Row {
    id: string;
    description: string;
    max: number;
    points: number | null;
    comment: string;
    /** The AI's, to compare with; undefined if it has none for this criterion. */
    ai: { points: number; comment: string } | undefined;
    /** What was typed was above the maximum (or below 0), so the field shows the limit. */
    adjusted: boolean;
}

/** The AI grade the teacher sees here; a newer one, in meanwhile, has to be looked at first. */
const seenGradeId: number = props.detail.grade?.id ?? 0;
/** A blank or failed answer has no points of the AI worth starting from. */
const graded = props.detail.grade?.outcome === "graded" ? props.detail.grade : undefined;

const rows = ref<Row[]>(
    props.detail.criteria.map((criterion) => {
        const ai = graded?.breakdown.find((c) => c.criterion_id === criterion.id);
        const own = props.detail.own_grade?.breakdown.find((c) => c.criterion_id === criterion.id);
        const start = own ?? ai;
        return {
            id: criterion.id,
            description: criterion.description,
            max: criterion.max_points,
            points: start?.points ?? null,
            comment: start?.comment ?? "",
            ai: ai && { points: ai.points, comment: ai.comment },
            adjusted: false,
        };
    }),
);
const feedback = ref<string>(props.detail.own_grade?.feedback ?? graded?.feedback ?? "");
const reason = ref<OverrideReason | undefined>(props.detail.own_grade?.reason ?? undefined);
const note = ref<string>(props.detail.own_grade?.note ?? "");
watch(
    [rows, feedback],
    () => {
        emit("edited");
    },
    { deep: true },
);
/** Saving was tried: what's missing shows now. */
const tried = ref<boolean>(false);

const total = computed<number>(() => rows.value.reduce((sum, row) => sum + (row.points ?? 0), 0));
const complete = computed<boolean>(() => rows.value.every((row) => row.points !== null));
/** The AI graded it, and some points differ from its. */
const changed = computed<boolean>(
    () => graded !== undefined && rows.value.some((row) => row.points !== row.ai?.points),
);
const replyMissing = computed<boolean>(() => props.reply && feedback.value.trim() === "");
const reasons = computed(() =>
    OVERRIDE_REASONS.map((value) => ({ value, label: t(`review.reasons.${value}`) })),
);

/** Its points changed, but the student would still read the AI's comment for them. */
function commentKept(row: Row): boolean {
    return (
        row.ai !== undefined &&
        row.ai.comment !== "" &&
        row.points !== null &&
        row.points !== row.ai.points &&
        row.comment === row.ai.comment
    );
}

const form = useTemplateRef<HTMLFormElement>("form");
onMounted(async () => {
    await nextTick();
    const first = form.value?.querySelector<HTMLInputElement>("input");
    first?.focus();
    first?.select();
});

/** Enter in a one-line field goes to the next criterion's points; only ⌘/Ctrl + Enter saves. */
function toNextPoints(event: KeyboardEvent): void {
    const field = event.target;
    if (event.metaKey || event.ctrlKey || !(field instanceof HTMLInputElement)) {
        return;
    }
    event.preventDefault();
    const fields = [...(form.value?.querySelectorAll<HTMLInputElement>("li input") ?? [])];
    const next = fields[fields.indexOf(field) + 1];
    if (next && fields.includes(field)) {
        next.focus();
        next.select();
    }
}

/** The first message about what stops saving may be out of sight: the form is long. */
async function showWhatsMissing(): Promise<void> {
    await nextTick();
    form.value
        ?.querySelector(
            "[data-points-missing], [data-adjusted], [data-reason], [data-reply-missing]",
        )
        ?.scrollIntoView({ block: "center" });
}

/** Criteria whose adjusted points the teacher has seen: saving again takes them. */
const accepted = new Set<string>();

async function save(): Promise<void> {
    // Leaving the field tidies its value up: one that had to be changed is shown first.
    if (document.activeElement instanceof HTMLElement) {
        document.activeElement.blur();
    }
    await nextTick();
    tried.value = true;
    const unseen: Row[] = rows.value.filter((row) => row.adjusted && !accepted.has(row.id));
    unseen.forEach((row) => accepted.add(row.id));
    if (
        unseen.length > 0 ||
        !complete.value ||
        replyMissing.value ||
        (changed.value && !reason.value)
    ) {
        await showWhatsMissing();
        return;
    }
    emit("save", {
        ai_grade_id: seenGradeId,
        breakdown: Object.fromEntries(
            rows.value.map((row) => [row.id, { points: row.points ?? 0, comment: row.comment }]),
        ),
        feedback: feedback.value,
        reason: changed.value ? (reason.value ?? null) : null,
        note: note.value,
    });
}

/** The field emits the new value first, then that it isn't what was typed. */
function typed(row: Row, value: number | null): void {
    row.points = value;
    row.adjusted = false;
}
function moved(row: Row): void {
    row.adjusted = true;
    accepted.delete(row.id);
}
</script>

<template>
    <form
        :id="FORM_ID"
        ref="form"
        class="flex flex-col gap-5"
        data-own-form
        @submit.prevent="save"
        @keydown.enter="toNextPoints"
    >
        <section class="flex flex-col gap-2">
            <h3 class="flex items-baseline justify-between font-semibold text-highlighted">
                {{ t("review.yourPoints") }}
                <span class="tabular-nums" data-own-total>{{
                    t("results.points", {
                        points: format.points(total),
                        max: format.points(detail.max_points),
                    })
                }}</span>
            </h3>
            <ul class="divide-y divide-default overflow-hidden rounded-lg ring-1 ring-default">
                <li
                    v-for="row in rows"
                    :key="row.id"
                    class="flex flex-col gap-2 p-3"
                    :data-own-criterion="row.id"
                >
                    <div class="flex items-center gap-3">
                        <div class="flex min-w-0 flex-1 flex-col">
                            <InlineCode
                                class="text-sm font-medium text-highlighted"
                                :text="row.description"
                            />
                            <span
                                v-if="row.ai && row.ai.points !== row.points"
                                class="text-xs text-muted tabular-nums"
                                >{{
                                    t("review.aiGave", { points: format.points(row.ai.points) })
                                }}</span
                            >
                        </div>
                        <PointsInput
                            :model-value="row.points"
                            :step="detail.point_step"
                            :max="row.max"
                            class="w-32 shrink-0"
                            @update:model-value="(value) => typed(row, value)"
                            @adjusted="moved(row)"
                        />
                        <span class="w-8 shrink-0 text-sm text-muted tabular-nums"
                            >/ {{ format.points(row.max) }}</span
                        >
                    </div>
                    <p v-if="row.adjusted" class="text-xs text-warning" data-adjusted>
                        {{ t("review.adjusted", { max: format.points(row.max) }) }}
                    </p>
                    <p
                        v-if="tried && row.points === null"
                        class="text-xs text-error"
                        data-points-missing
                    >
                        {{ t("review.pointsMissing") }}
                    </p>
                    <UTextarea
                        v-model="row.comment"
                        :rows="1"
                        autoresize
                        :maxlength="5000"
                        size="sm"
                        :placeholder="t('review.commentPlaceholder')"
                        :aria-label="t('review.commentFor', { criterion: row.description })"
                        class="w-full"
                    />
                    <p v-if="commentKept(row)" class="text-xs text-warning" data-comment-kept>
                        {{ t("review.commentKept") }}
                    </p>
                </li>
            </ul>
        </section>

        <UFormField
            :error="tried && replyMissing ? t('contested.replyMissing') : undefined"
            :data-reply-missing="tried && replyMissing ? '' : undefined"
        >
            <template #label>
                <span class="flex items-center gap-1.5">
                    {{ reply ? t("contested.reply") : t("results.feedback") }}
                    <InfoTip :text="reply ? t('contested.replyHint') : t('results.feedbackHint')" />
                </span>
            </template>
            <UTextarea
                v-model="feedback"
                :rows="3"
                autoresize
                :maxlength="5000"
                class="w-full"
                data-own-feedback
            />
        </UFormField>

        <template v-if="changed">
            <UFormField
                :error="tried && !reason ? t('errors.reason_missing') : undefined"
                data-reason
            >
                <template #label>
                    <span class="flex items-center gap-1.5">
                        {{ t("review.reason") }}
                        <InfoTip :text="t('review.reasonHint')" />
                    </span>
                </template>
                <URadioGroup
                    v-model="reason"
                    :items="reasons"
                    orientation="horizontal"
                    variant="card"
                    size="sm"
                    indicator="hidden"
                    :ui="{ fieldset: 'flex-wrap gap-2', item: 'px-3 py-1.5' }"
                />
            </UFormField>
            <UFormField :label="t('review.note')" :hint="t('common.optional')">
                <UInput v-model="note" :maxlength="5000" class="w-full" data-own-note />
            </UFormField>
        </template>
    </form>
</template>
