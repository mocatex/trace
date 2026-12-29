<script setup lang="ts">
/**
 * The Evaluation step's comparison (M9 step 3): how close the AI's grades come to the
 * teacher's own points. Four numbers for the whole exam, a table per exercise, the scatter
 * chart and the spread of differences (filtered by exercise), the marks per student, and the
 * answers where the AI is furthest off, each opening in the answer panel of the Grading step.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ComparedAnswer, Evaluation, EvaluationMetrics } from "@/api/evaluation";
import type { Student } from "@/api/students";
import AnswerResultPanel from "@/components/AnswerResultPanel.vue";
import DifferenceHistogram from "@/components/DifferenceHistogram.vue";
import InfoTip from "@/components/InfoTip.vue";
import PointsScatter from "@/components/PointsScatter.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useFormat } from "@/composables/useFormat";
import {
    binWidth,
    byMarkGap,
    differenceBins,
    disagreements,
    markPosition,
    scatterPoints,
} from "@/evaluationView";
import { studentName } from "@/matching";
import type { Stop } from "@/review";

const props = defineProps<{
    evaluation: Evaluation;
    students: readonly Student[];
    /** Each exercise as the points file names it ("1", "A 1"), in the exam's order. */
    headings: ReadonlyMap<number, string>;
    maxPoints: ReadonlyMap<number, number>;
}>();
const emit = defineEmits<{
    /** An answer was graded again from its panel: the comparison loads again. */
    changed: [];
}>();

const { t } = useI18n();
const format = useFormat();

/** How many disagreements show before "Show all". */
const FIRST: number = 8;
const ALL = "all";

const names = computed<Map<number, string>>(
    () => new Map(props.students.map((s) => [s.id, studentName(s)])),
);
function nameOf(studentId: number): string {
    return names.value.get(studentId) ?? `#${String(studentId)}`;
}

function number(value: number | null | undefined, show: (v: number) => string): string {
    return value === null || value === undefined ? "–" : show(value);
}

function lean(bias: number | null | undefined): string {
    if (bias === null || bias === undefined) {
        return "";
    }
    if (bias === 0) {
        return t("evaluation.lean.none");
    }
    return bias > 0 ? t("evaluation.lean.more") : t("evaluation.lean.less");
}

interface Tile {
    key: string;
    value: string;
    unit: string;
    note: string;
}

const tiles = computed<Tile[]>(() => {
    const overall: EvaluationMetrics = props.evaluation.overall;
    const marks: EvaluationMetrics = props.evaluation.marks;
    return [
        {
            key: "difference",
            value: number(overall.mean_absolute_difference, format.points),
            unit: t("evaluation.tiles.points"),
            note: t("evaluation.tiles.differenceNote"),
        },
        {
            key: "withinStep",
            value: number(overall.within_one_step, format.share),
            unit: "",
            note: t("evaluation.tiles.ofAnswers", { n: overall.pairs }, overall.pairs),
        },
        {
            key: "bias",
            value: number(overall.bias, format.signed),
            unit: t("evaluation.tiles.points"),
            note: lean(overall.bias),
        },
        {
            key: "marks",
            value: number(marks.mean_absolute_difference, format.points),
            unit: "",
            note:
                marks.within_one_step === null
                    ? t("evaluation.tiles.noMarks")
                    : t(
                          "evaluation.tiles.marksNote",
                          { share: format.share(marks.within_one_step), n: marks.pairs },
                          marks.pairs,
                      ),
        },
    ];
});

// ── The filter: one exercise, or all ───────────────────────────────────────────────────
const exercise = ref<string>(ALL);
const exerciseItems = computed(() => [
    { label: t("evaluation.allExercises"), value: ALL },
    ...[...props.headings].map(([id, heading]) => ({
        label: t("evaluation.exercise", { label: heading }),
        value: String(id),
    })),
]);
const shown = computed<ComparedAnswer[]>(() =>
    exercise.value === ALL
        ? props.evaluation.answers
        : props.evaluation.answers.filter((a) => String(a.exercise_id) === exercise.value),
);
const axisMax = computed<number>(() => {
    const of: number[] =
        exercise.value === ALL
            ? [...props.maxPoints.values()]
            : [props.maxPoints.get(Number(exercise.value)) ?? 0];
    return Math.max(1, ...of);
});

// ── Marks per student ──────────────────────────────────────────────────────────────────
const markRows = computed(() => byMarkGap(props.evaluation.students, nameOf));
const MARK_TICKS: number[] = [1, 2, 3, 4, 5, 6];

function percent(mark: number): string {
    return `${String(markPosition(mark) * 100)}%`;
}

// ── Biggest disagreements ──────────────────────────────────────────────────────────────
const showAll = ref<boolean>(false);
const disagreeing = computed<ComparedAnswer[]>(() => disagreements(shown.value));
const listed = computed<ComparedAnswer[]>(() =>
    showAll.value ? disagreeing.value : disagreeing.value.slice(0, FIRST),
);
const openSheet = ref<Stop>();
const order = computed<number[]>(() => listed.value.map((a) => a.answer.sheet_id));
</script>

<template>
    <div class="flex flex-col gap-8" data-comparison>
        <dl class="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <div
                v-for="tile in tiles"
                :key="tile.key"
                class="flex flex-col gap-1 rounded-xl border border-default px-4 py-3"
                :data-tile="tile.key"
            >
                <dt class="flex items-center gap-1.5 text-sm text-muted">
                    {{ t(`evaluation.tiles.${tile.key}`) }}
                    <InfoTip :text="t(`evaluation.tiles.${tile.key}Info`)" />
                </dt>
                <dd class="flex items-baseline gap-1.5">
                    <span class="text-2xl font-semibold text-highlighted">{{ tile.value }}</span>
                    <span v-if="tile.unit" class="text-sm text-muted">{{ tile.unit }}</span>
                </dd>
                <dd class="text-xs text-muted">{{ tile.note }}</dd>
            </div>
        </dl>

        <section class="flex flex-col gap-3">
            <SectionTitle>{{ t("evaluation.perExercise") }}</SectionTitle>
            <div class="overflow-x-auto rounded-xl border border-default">
                <table class="w-full text-sm" data-exercise-table>
                    <thead class="bg-elevated/50 text-xs text-muted uppercase">
                        <tr>
                            <th class="px-4 py-2.5 text-start font-medium">
                                {{ t("evaluation.columns.exercise") }}
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium">
                                {{ t("evaluation.columns.compared") }}
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium">
                                {{ t("evaluation.tiles.difference") }}
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium">
                                {{ t("evaluation.tiles.withinStep") }}
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium">
                                {{ t("evaluation.tiles.bias") }}
                            </th>
                            <th class="px-4 py-2.5 text-start font-medium">
                                {{ t("evaluation.columns.notCompared") }}
                            </th>
                        </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                        <tr
                            v-for="row in evaluation.exercises"
                            :key="row.exercise_id"
                            :data-exercise="row.exercise_id"
                        >
                            <td class="px-4 py-2 font-medium text-highlighted">
                                {{ headings.get(row.exercise_id) ?? "" }}
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ row.metrics.pairs }}
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ number(row.metrics.mean_absolute_difference, format.points) }}
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ number(row.metrics.within_one_step, format.share) }}
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ number(row.metrics.bias, format.signed) }}
                            </td>
                            <td class="px-4 py-2 text-muted">
                                <span v-if="row.ai_missing > 0" class="me-3" data-ai-missing>
                                    {{
                                        t(
                                            "evaluation.aiMissing",
                                            { n: row.ai_missing },
                                            row.ai_missing,
                                        )
                                    }}
                                </span>
                                <span v-if="row.teacher_missing > 0" data-teacher-missing>
                                    {{
                                        t(
                                            "evaluation.teacherMissing",
                                            { n: row.teacher_missing },
                                            row.teacher_missing,
                                        )
                                    }}
                                </span>
                                <span
                                    v-if="row.ai_missing === 0 && row.teacher_missing === 0"
                                    class="text-dimmed"
                                    >–</span
                                >
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </section>

        <section class="flex flex-col gap-4">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <SectionTitle>{{ t("evaluation.charts") }}</SectionTitle>
                <USelect
                    v-model="exercise"
                    :items="exerciseItems"
                    class="w-48"
                    :aria-label="t('evaluation.filter')"
                    data-exercise-filter
                />
            </div>
            <div class="grid gap-4 lg:grid-cols-2">
                <figure class="flex flex-col gap-2 rounded-xl border border-default p-4">
                    <figcaption class="flex items-center gap-1.5 text-sm font-medium">
                        {{ t("evaluation.chart.scatterTitle") }}
                        <InfoTip :text="t('evaluation.chart.scatterInfo')" />
                    </figcaption>
                    <PointsScatter :points="scatterPoints(shown)" :max="axisMax" />
                </figure>
                <figure class="flex flex-col gap-2 rounded-xl border border-default p-4">
                    <figcaption class="flex items-center gap-1.5 text-sm font-medium">
                        {{ t("evaluation.chart.spreadTitle") }}
                        <InfoTip :text="t('evaluation.chart.spreadInfo')" />
                    </figcaption>
                    <DifferenceHistogram :bins="differenceBins(shown)" :width="binWidth(shown)" />
                    <ul class="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" data-legend>
                        <li
                            v-for="key in ['less', 'same', 'more']"
                            :key="key"
                            class="flex items-center gap-1.5"
                        >
                            <span
                                class="trace-chart inline-block size-2.5 rounded-sm"
                                :style="{ background: `var(--viz-${key})` }"
                            />
                            {{ t(`evaluation.chart.legend.${key}`) }}
                        </li>
                    </ul>
                </figure>
            </div>
        </section>

        <section class="flex flex-col gap-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <SectionTitle :count="markRows.length" :info="t('evaluation.marksInfo')">
                    {{ t("evaluation.marks") }}
                </SectionTitle>
                <ul class="trace-chart flex gap-4 text-xs text-muted" data-marks-legend>
                    <li class="flex items-center gap-1.5">
                        <span class="size-2.5 rounded-full bg-(--viz-series-1)" />
                        {{ t("evaluation.yourMark") }}
                    </li>
                    <li class="flex items-center gap-1.5">
                        <span class="size-2.5 rounded-full bg-(--viz-series-2)" />
                        {{ t("evaluation.aiMark") }}
                    </li>
                </ul>
            </div>
            <p v-if="evaluation.incomplete_students > 0" class="text-sm text-muted" data-incomplete>
                {{
                    t(
                        "evaluation.incomplete",
                        { n: evaluation.incomplete_students },
                        evaluation.incomplete_students,
                    )
                }}
            </p>
            <div
                v-if="markRows.length > 0"
                class="trace-chart overflow-x-auto rounded-xl border border-default"
            >
                <table class="w-full text-sm" data-marks-table>
                    <thead class="bg-elevated/50 text-xs text-muted uppercase">
                        <tr>
                            <th class="px-4 py-2.5 text-start font-medium">
                                {{ t("evaluation.student") }}
                            </th>
                            <th class="w-full min-w-48 px-6 py-2.5 font-medium">
                                <div class="relative h-4">
                                    <span
                                        v-for="tick in MARK_TICKS"
                                        :key="tick"
                                        class="absolute -translate-x-1/2 font-normal tabular-nums"
                                        :style="{ left: percent(tick) }"
                                        >{{ tick }}</span
                                    >
                                </div>
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium whitespace-nowrap">
                                {{ t("evaluation.yourMark") }}
                            </th>
                            <th class="px-3 py-2.5 text-end font-medium whitespace-nowrap">
                                {{ t("evaluation.aiMark") }}
                            </th>
                            <th class="px-4 py-2.5 text-end font-medium">
                                {{ t("evaluation.gap") }}
                            </th>
                        </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                        <tr
                            v-for="row in markRows"
                            :key="row.student_id"
                            :data-marks="row.student_id"
                        >
                            <td class="px-4 py-2 font-medium whitespace-nowrap text-highlighted">
                                {{ nameOf(row.student_id) }}
                            </td>
                            <td class="px-6 py-2">
                                <div class="relative h-4" aria-hidden="true">
                                    <span
                                        class="absolute top-1/2 h-px w-full -translate-y-1/2 bg-(--ui-border)"
                                    />
                                    <span
                                        class="absolute top-1/2 h-0.5 -translate-y-1/2 bg-(--ui-border-accented)"
                                        :style="{
                                            left: percent(Math.min(row.teacher_mark, row.ai_mark)),
                                            width: `${String(Math.abs(markPosition(row.ai_mark) - markPosition(row.teacher_mark)) * 100)}%`,
                                        }"
                                    />
                                    <span
                                        class="absolute top-1/2 size-3 -translate-1/2 rounded-full bg-(--viz-series-1) ring-2 ring-(--ui-bg)"
                                        :style="{ left: percent(row.teacher_mark) }"
                                    />
                                    <span
                                        class="absolute top-1/2 size-3 -translate-1/2 rounded-full bg-(--viz-series-2) ring-2 ring-(--ui-bg)"
                                        :style="{ left: percent(row.ai_mark) }"
                                    />
                                </div>
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ format.points(row.teacher_mark) }}
                            </td>
                            <td class="px-3 py-2 text-end tabular-nums">
                                {{ format.points(row.ai_mark) }}
                            </td>
                            <td
                                class="px-4 py-2 text-end font-medium tabular-nums"
                                :class="
                                    Math.abs(row.mark_difference) > 0.5
                                        ? 'text-highlighted'
                                        : 'text-muted'
                                "
                            >
                                {{ format.signed(row.mark_difference) }}
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </section>

        <section class="flex flex-col gap-3">
            <SectionTitle :count="disagreeing.length" :info="t('evaluation.disagreementsInfo')">
                {{ t("evaluation.disagreements") }}
            </SectionTitle>
            <p v-if="disagreeing.length === 0" class="text-sm text-muted" data-no-disagreements>
                {{ t("evaluation.noDisagreements") }}
            </p>
            <ul
                v-else
                class="grid gap-4"
                style="grid-template-columns: repeat(auto-fill, minmax(18rem, 1fr))"
                data-disagreements
            >
                <li v-for="item in listed" :key="item.answer.sheet_id">
                    <button
                        type="button"
                        class="flex w-full flex-col gap-2 rounded-lg p-2 text-start ring-1 ring-default transition hover:bg-elevated/60 hover:ring-primary"
                        :data-disagreement="item.answer.sheet_id"
                        @click="openSheet = item.answer.sheet_id"
                    >
                        <div class="flex items-start gap-2">
                            <div class="flex min-w-0 flex-col">
                                <span class="font-semibold text-highlighted">
                                    {{
                                        t("evaluation.exercise", {
                                            label: headings.get(item.exercise_id) ?? "",
                                        })
                                    }}
                                </span>
                                <span class="truncate text-xs text-muted">
                                    {{
                                        item.answer.student
                                            ? studentName(item.answer.student)
                                            : t("regions.copy", { n: item.answer.copy_number })
                                    }}
                                </span>
                            </div>
                            <UBadge
                                class="ms-auto shrink-0 tabular-nums"
                                color="neutral"
                                variant="subtle"
                                :icon="
                                    item.difference > 0
                                        ? 'i-lucide-arrow-up-right'
                                        : 'i-lucide-arrow-down-right'
                                "
                                :label="
                                    t('evaluation.pointsGap', {
                                        teacher: format.points(item.teacher_points),
                                        ai: format.points(item.ai_points),
                                    })
                                "
                            />
                        </div>
                        <template v-for="(part, index) in item.answer.parts" :key="index">
                            <img
                                v-if="part.grid_url"
                                :src="part.grid_url"
                                loading="lazy"
                                class="pointer-events-none block max-h-48 w-full rounded-sm bg-white object-cover object-top ring-1 ring-default"
                                :alt="
                                    t('regions.check.alt', {
                                        copy: item.answer.copy_number,
                                        label: headings.get(item.exercise_id) ?? '',
                                        n: index + 1,
                                    })
                                "
                            />
                        </template>
                    </button>
                </li>
            </ul>
            <UButton
                v-if="disagreeing.length > FIRST"
                class="self-start"
                color="neutral"
                variant="outline"
                :label="
                    showAll
                        ? t('evaluation.showFewer')
                        : t('evaluation.showAll', { n: disagreeing.length })
                "
                data-show-all
                @click="showAll = !showAll"
            />
        </section>

        <AnswerResultPanel v-model:stop="openSheet" :order="order" @changed="emit('changed')" />
    </div>
</template>
