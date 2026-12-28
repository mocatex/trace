<script setup lang="ts">
/**
 * The Evaluation step of an evaluation exam (M9): the teacher's own points, imported from a
 * CSV file (a template with the class and the exercises to fill in), shown as a table of
 * students and exercises. Comparing them with the AI's grades comes in the next steps of M9.
 */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { fetchClass } from "@/api/classes";
import {
    deleteReferencePoints,
    fetchReferencePoints,
    pointsTemplateUrl,
    type StudentPoints,
} from "@/api/evaluation";
import type { Exam } from "@/api/exams";
import type { Student } from "@/api/students";
import EmptyState from "@/components/EmptyState.vue";
import InfoTip from "@/components/InfoTip.vue";
import PointsFileModal from "@/components/PointsFileModal.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { studentName } from "@/matching";

import { useExamOfPage } from "./examContext";

const { t } = useI18n();
const format = useFormat();
const overlay = useOverlay();
const toast = useToast();
const confirm = useConfirm();
const exam = useExamOfPage();

const points = useResource<StudentPoints[]>(() =>
    exam.data.value ? fetchReferencePoints(exam.data.value.id) : Promise.resolve([]),
);
const students = useResource<Student[]>(async () =>
    exam.data.value ? (await fetchClass(exam.data.value.course.school_class.id)).students : [],
);

const changeable = computed<boolean>(() =>
    exam.data.value ? !courseArchived(exam.data.value.course) : false,
);

interface Column {
    exerciseId: number;
    heading: string;
    maxPoints: number;
}

/** The exercises as the file names them: "1", "2a"; with variants "A 1", "B 1". */
const columns = computed<Column[]>(() => {
    const current: Exam | undefined = exam.data.value;
    if (!current) {
        return [];
    }
    const variants: boolean = current.mode === "variants";
    return current.forms.flatMap((form) =>
        form.exercises.map((exercise) => ({
            exerciseId: exercise.id,
            heading: variants ? `${form.label ?? ""} ${exercise.label}` : exercise.label,
            maxPoints: exercise.max_points,
        })),
    );
});
const headings = computed<Map<number, string>>(
    () => new Map(columns.value.map((c) => [c.exerciseId, c.heading])),
);

interface Row {
    studentId: number;
    name: string;
    points: Record<string, number>;
    total: number;
}

const rows = computed<Row[]>(() => {
    const byId = new Map<number, Student>((students.data.value ?? []).map((s) => [s.id, s]));
    return (points.data.value ?? [])
        .map((given) => {
            const student: Student | undefined = byId.get(given.student_id);
            return {
                studentId: given.student_id,
                name: student ? studentName(student) : `#${String(given.student_id)}`,
                points: given.points,
                total: Object.values(given.points).reduce((sum, p) => sum + p, 0),
            };
        })
        .toSorted((a, b) => a.name.localeCompare(b.name));
});

function cell(row: Row, column: Column): string {
    const value: number | undefined = row.points[String(column.exerciseId)];
    return value === undefined ? "–" : format.points(value);
}

async function upload(): Promise<void> {
    if (!exam.data.value) {
        return;
    }
    const modal = overlay.create(PointsFileModal, { destroyOnClose: true });
    const saved: StudentPoints[] | undefined = await modal.open({
        examId: exam.data.value.id,
        students: students.data.value ?? [],
        headings: headings.value,
    }).result;
    if (saved) {
        await points.reload();
        toast.add({
            title: t("evaluation.saved", { n: saved.length }, saved.length),
            icon: "i-lucide-check",
        });
    }
}

async function removeAll(): Promise<void> {
    if (!exam.data.value) {
        return;
    }
    const yes: boolean = await confirm({
        title: t("evaluation.deleteTitle"),
        description: t("evaluation.deleteText"),
        confirmLabel: t("evaluation.deleteConfirm"),
    });
    if (!yes) {
        return;
    }
    try {
        await deleteReferencePoints(exam.data.value.id);
        await points.reload();
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-alert" });
    }
}
</script>

<template>
    <section v-if="exam.data.value" class="flex flex-col gap-4" data-evaluation>
        <div class="flex flex-wrap items-center justify-between gap-3">
            <SectionTitle :count="rows.length" :info="t('evaluation.yourPointsInfo')">
                {{ t("evaluation.yourPoints") }}
            </SectionTitle>
            <div class="flex flex-wrap items-center gap-2">
                <UButton
                    icon="i-lucide-download"
                    color="neutral"
                    variant="outline"
                    :label="t('evaluation.template')"
                    :href="pointsTemplateUrl(exam.data.value.id)"
                    download
                    data-template
                />
                <UButton
                    v-if="changeable"
                    icon="i-lucide-upload"
                    :label="t('evaluation.upload')"
                    :disabled="!students.data.value"
                    data-upload-points
                    @click="upload"
                />
                <UButton
                    v-if="changeable && rows.length > 0"
                    icon="i-lucide-trash-2"
                    color="neutral"
                    variant="ghost"
                    :aria-label="t('evaluation.deleteTitle')"
                    :title="t('evaluation.deleteTitle')"
                    data-delete-points
                    @click="removeAll"
                />
            </div>
        </div>

        <UAlert
            v-if="points.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(points.error.value)"
        />
        <EmptyState
            v-else-if="points.data.value && rows.length === 0"
            icon="i-lucide-file-spreadsheet"
            :text="t('evaluation.none')"
        />
        <div v-else-if="points.data.value" class="overflow-x-auto rounded-xl border border-default">
            <table class="w-full text-sm" data-points-table>
                <thead class="bg-elevated/50 text-xs text-muted uppercase">
                    <tr>
                        <th class="px-4 py-2.5 text-start font-medium">
                            {{ t("evaluation.student") }}
                        </th>
                        <th
                            v-for="column in columns"
                            :key="column.exerciseId"
                            class="px-3 py-2.5 text-end font-medium whitespace-nowrap"
                        >
                            {{ column.heading }}
                            <span class="font-normal normal-case">
                                / {{ format.points(column.maxPoints) }}
                            </span>
                        </th>
                        <th class="px-4 py-2.5 text-end font-medium">
                            {{ t("evaluation.total") }}
                        </th>
                    </tr>
                </thead>
                <tbody class="divide-y divide-default">
                    <tr v-for="row in rows" :key="row.studentId" :data-student="row.studentId">
                        <td class="px-4 py-2 font-medium text-highlighted">{{ row.name }}</td>
                        <td
                            v-for="column in columns"
                            :key="column.exerciseId"
                            class="px-3 py-2 text-end tabular-nums"
                            :class="
                                row.points[String(column.exerciseId)] === undefined
                                    ? 'text-dimmed'
                                    : ''
                            "
                        >
                            {{ cell(row, column) }}
                        </td>
                        <td class="px-4 py-2 text-end font-medium text-highlighted tabular-nums">
                            {{ format.points(row.total) }}
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>
        <p class="flex items-center gap-2 text-sm text-muted">
            <UIcon name="i-lucide-hourglass" class="size-4 shrink-0" />
            {{ t("evaluation.comparisonLater") }}
            <InfoTip :text="t('steps.about.evaluation')" />
        </p>
    </section>
</template>
