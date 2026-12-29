<script setup lang="ts">
/**
 * Everyone's results (spec §4.9): a row per copy, a column per exercise with the points and how
 * they came about, then the total and the mark. A table per variant, as their exercises differ.
 * A click on a cell opens the answer; ← and → then go through that copy's answers. A click on a
 * name (if names are shown) opens the student panel.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import type { Review } from "@/api/review";
import NameButton from "@/components/NameButton.vue";
import StudentPanel from "@/components/StudentPanel.vue";
import { useFormat } from "@/composables/useFormat";
import { MARK_TEXT, markColor } from "@/markColors";
import { showNames, whose } from "@/results";
import { CELL_STATES, cellState, type CellState } from "@/review";

const props = defineProps<{ forms: Exam["forms"]; review: Review }>();
const emit = defineEmits<{
    open: [sheetId: number, among: number[]];
    /** A student's name was corrected. */
    renamed: [];
}>();

const { t, locale } = useI18n();
const format = useFormat();

/** The student in the panel. */
const student = ref<number>();

interface Cell {
    exercise: ExerciseAnswers;
    answer: AnswerResult;
    state: CellState;
}
interface Row {
    /** Any of its answers: they all say whose copy it is. */
    copy: AnswerResult;
    cells: Cell[];
    result: Review["copies"][number];
}

const LOOKS: Record<CellState, { icon: string; class: string } | undefined> = {
    ai: undefined,
    to_check: { icon: "i-lucide-circle-dot", class: "text-warning" },
    approved: { icon: "i-lucide-check", class: "text-primary" },
    own: { icon: "i-lucide-pen-line", class: "text-primary" },
    vetoed: { icon: "i-lucide-message-square-warning", class: "text-primary" },
    by_hand: { icon: "i-lucide-hand", class: "text-error" },
    waiting: { icon: "i-lucide-history", class: "text-muted" },
};

const tables = computed(() => {
    const items = new Map(props.review.items.map((item) => [item.sheet_id, item]));
    return props.forms.flatMap((form) => {
        const ids = new Set(form.exercises.map((e) => e.id));
        const exercises = props.review.exercises.filter((e) => ids.has(e.exercise_id));
        const rows: Row[] = props.review.copies.flatMap((result) => {
            const cells: Cell[] = exercises.flatMap((exercise) =>
                exercise.answers
                    .filter((answer) => answer.copy_id === result.copy_id)
                    .map((answer) => ({
                        exercise,
                        answer,
                        state: cellState(answer, items.get(answer.sheet_id)),
                    })),
            );
            const copy: AnswerResult | undefined = cells[0]?.answer;
            return copy ? [{ copy, cells, result }] : [];
        });
        return rows.length > 0
            ? [
                  {
                      id: form.id,
                      variant:
                          form.kind === "variant" && props.forms.length > 1 ? form.label : null,
                      exercises,
                      rows: sorted(rows),
                  },
              ]
            : [];
    });
});

/** With names by name, else by copy number (the order they come in). */
function sorted(rows: Row[]): Row[] {
    return showNames.value
        ? rows.toSorted((a, b) =>
              whose(a.copy, true).localeCompare(whose(b.copy, true), locale.value),
          )
        : rows;
}

/** The legend explains only what is there. */
const states = computed<CellState[]>(() => {
    const found = new Set(
        tables.value.flatMap((table) => table.rows.flatMap((r) => r.cells.map((c) => c.state))),
    );
    return CELL_STATES.filter((state) => found.has(state)).toReversed();
});

const absent = computed<string>(() =>
    showNames.value
        ? t("reviewTable.absentNames", {
              names: props.review.absent.map((s) => `${s.last_name} ${s.first_name}`).join(", "),
          })
        : t("reviewTable.absent", { n: props.review.absent.length }, props.review.absent.length),
);

function pointsOf({ answer, state }: Cell): string {
    return answer.points === null || state === "waiting" || state === "by_hand"
        ? "–"
        : format.points(answer.points);
}
</script>

<template>
    <div class="flex flex-col gap-6" data-review-table>
        <section v-for="table in tables" :key="table.id" class="flex flex-col gap-3">
            <h2 v-if="table.variant" class="font-semibold text-highlighted">{{ table.variant }}</h2>
            <div class="overflow-x-auto rounded-lg ring-1 ring-default">
                <table class="w-full border-separate border-spacing-0 text-sm tabular-nums">
                    <thead>
                        <tr
                            class="*:border-b *:border-default *:bg-elevated *:px-3 *:py-2 *:font-medium"
                        >
                            <th class="sticky left-0 z-10 text-start text-muted">
                                {{ t(showNames ? "reviewTable.student" : "reviewTable.copy") }}
                            </th>
                            <th
                                v-for="exercise in table.exercises"
                                :key="exercise.exercise_id"
                                class="text-end whitespace-nowrap text-highlighted"
                                :title="exercise.title ?? undefined"
                            >
                                {{ exercise.label }}
                                <span class="font-normal text-muted"
                                    >/ {{ format.points(exercise.max_points) }}</span
                                >
                            </th>
                            <th
                                class="border-s text-end whitespace-nowrap text-highlighted"
                                data-total-head
                            >
                                {{ t("reviewTable.total") }}
                                <span class="font-normal text-muted"
                                    >/
                                    {{ format.points(table.rows[0]?.result.max_points ?? 0) }}</span
                                >
                            </th>
                            <th class="text-end text-highlighted">{{ t("reviewTable.mark") }}</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr
                            v-for="(row, index) in table.rows"
                            :key="row.result.copy_id"
                            class="group *:border-default"
                            :class="{ '*:border-b': index < table.rows.length - 1 }"
                            :data-row="row.result.copy_id"
                        >
                            <th
                                class="sticky left-0 z-10 bg-default px-3 py-2 text-start font-normal whitespace-nowrap"
                            >
                                <NameButton
                                    v-if="showNames && row.copy.student"
                                    class="font-medium text-highlighted"
                                    :name="whose(row.copy, true)"
                                    @click="student = row.copy.student.id"
                                />
                                <template v-else>
                                    <span class="font-medium text-highlighted">{{
                                        t("regions.copy", { n: row.copy.copy_number })
                                    }}</span>
                                    <span class="ms-2 font-mono text-xs text-muted">{{
                                        row.copy.pseudonym
                                    }}</span>
                                </template>
                            </th>
                            <td v-for="cell in row.cells" :key="cell.answer.sheet_id" class="p-0.5">
                                <button
                                    type="button"
                                    class="flex w-full items-center justify-end gap-1.5 rounded-md px-2.5 py-1.5 text-highlighted hover:bg-elevated focus-visible:outline-2 focus-visible:outline-primary"
                                    :title="t(`reviewTable.cell.${cell.state}`)"
                                    :aria-label="
                                        t('review.openAnswer', {
                                            copy: row.copy.copy_number,
                                            label: cell.exercise.label,
                                            state: `${pointsOf(cell)}, ${t(`reviewTable.cell.${cell.state}`)}`,
                                        })
                                    "
                                    :data-cell="cell.answer.sheet_id"
                                    :data-cell-state="cell.state"
                                    @click="
                                        emit(
                                            'open',
                                            cell.answer.sheet_id,
                                            row.cells.map((c) => c.answer.sheet_id),
                                        )
                                    "
                                >
                                    <UIcon
                                        v-if="LOOKS[cell.state]"
                                        :name="LOOKS[cell.state]?.icon ?? ''"
                                        class="size-3.5 shrink-0"
                                        :class="LOOKS[cell.state]?.class"
                                    />
                                    {{ pointsOf(cell) }}
                                </button>
                            </td>
                            <td
                                class="border-s px-3 py-2 text-end font-medium whitespace-nowrap text-highlighted"
                                data-total
                            >
                                <span
                                    v-if="row.result.missing > 0"
                                    class="me-2 text-xs font-normal text-muted"
                                    >{{
                                        t(
                                            "reviewTable.missing",
                                            { n: row.result.missing },
                                            row.result.missing,
                                        )
                                    }}</span
                                >{{ format.points(row.result.points) }}
                            </td>
                            <td
                                class="px-3 py-1.5 text-end font-semibold text-highlighted"
                                data-mark
                            >
                                <span
                                    v-if="row.result.mark !== null"
                                    class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center"
                                    :style="{
                                        backgroundColor: markColor(row.result.mark),
                                        color: MARK_TEXT,
                                    }"
                                    >{{ row.result.mark.toFixed(2) }}</span
                                >
                                <template v-else>–</template>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </section>
        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted" data-legend>
            <span v-for="state in states" :key="state" class="flex items-center gap-1.5">
                <UIcon
                    v-if="LOOKS[state]"
                    :name="LOOKS[state]?.icon ?? ''"
                    class="size-3.5"
                    :class="LOOKS[state]?.class"
                />{{ state === "ai" ? t("reviewTable.noSymbol") : t(`reviewTable.cell.${state}`) }}
            </span>
            <span v-if="review.absent.length > 0" class="ms-auto" data-absent>{{ absent }}</span>
        </div>
        <StudentPanel
            v-model="student"
            :order="
                tables.flatMap((table) => table.rows.flatMap((row) => row.copy.student?.id ?? []))
            "
            @changed="emit('renamed')"
        />
    </div>
</template>
