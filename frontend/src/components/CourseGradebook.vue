<script setup lang="ts">
/**
 * The gradebook of a course (spec §4.9): a row per student with the mark of every exam and the
 * module mark, their average by the exams' weights. Marks appear with an exam's release, at
 * first as provisional ones. A click on a name opens the student panel. Students who left stay in place, greyed out.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    fetchGradebook,
    setExamWeight,
    type Gradebook,
    type GradebookExam,
    type GradebookRow,
} from "@/api/gradebook";
import MarkBadge from "@/components/MarkBadge.vue";
import NameButton from "@/components/NameButton.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import StudentPanel from "@/components/StudentPanel.vue";
import WeightButton from "@/components/WeightButton.vue";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

const props = defineProps<{ courseId: number; readOnly: boolean }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const undo = useUndo();

const gradebook = useResource<Gradebook>(() => fetchGradebook(props.courseId));
defineExpose({ reload: gradebook.reload });

const exams = computed<GradebookExam[]>(() =>
    undo.withoutPending("exam", gradebook.data.value?.exams ?? []),
);
const rows = computed<GradebookRow[]>(() => gradebook.data.value?.rows ?? []);
/** The student in the panel. */
const shown = ref<number>();
const provisional = computed<ReadonlySet<number>>(
    () => new Set(exams.value.filter((e) => e.state === "provisional").map((e) => e.id)),
);

const markOf = (row: GradebookRow, exam: GradebookExam): number | undefined => row.marks[exam.id];
/** A module mark can still change as long as one of its marks can. */
function moduleProvisional(row: GradebookRow): boolean {
    return exams.value.some(
        (exam) =>
            exam.weight > 0 && provisional.value.has(exam.id) && markOf(row, exam) !== undefined,
    );
}

async function changeWeight(exam: GradebookExam, weight: number): Promise<void> {
    try {
        gradebook.data.value = await setExamWeight(exam.id, weight);
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    }
}

/** The module marks in the table's order, to paste beside a list of names. */
async function copyMarks(): Promise<void> {
    const text: string = rows.value.map((row) => row.module?.mark.toFixed(1) ?? "").join("\n");
    try {
        await navigator.clipboard.writeText(text);
        toast.add({ title: t("gradebook.copied"), color: "success", icon: "i-lucide-copy" });
    } catch {
        toast.add({
            title: t("final.copyFailed"),
            color: "error",
            icon: "i-lucide-circle-alert",
        });
    }
}
</script>

<template>
    <UAlert
        v-if="gradebook.error.value"
        color="error"
        variant="subtle"
        icon="i-lucide-circle-alert"
        :title="errorMessage(gradebook.error.value)"
    />
    <section v-else-if="exams.length > 0" class="flex flex-col gap-3" data-gradebook>
        <SectionTitle :info="t('gradebook.info')">{{ t("gradebook.title") }}</SectionTitle>
        <p v-if="rows.length === 0" class="text-muted">{{ t("students.empty") }}</p>
        <div v-else class="overflow-x-auto rounded-lg ring-1 ring-default">
            <table class="w-full border-separate border-spacing-0 text-sm tabular-nums">
                <thead>
                    <tr
                        class="*:border-b *:border-default *:bg-elevated *:px-3 *:py-2 *:align-bottom *:font-medium"
                    >
                        <th class="sticky left-0 z-10 text-start text-muted">
                            {{ t("reviewTable.student") }}
                        </th>
                        <th
                            v-for="exam in exams"
                            :key="exam.id"
                            class="text-end"
                            :data-exam="exam.id"
                        >
                            <div class="flex flex-col items-end">
                                <RouterLink
                                    :to="paths.exam(exam.id)"
                                    class="max-w-48 truncate text-highlighted hover:text-primary"
                                    :title="`${exam.title} · ${exam.code}`"
                                    >{{ exam.title }}</RouterLink
                                >
                                <span class="flex items-center gap-1 whitespace-nowrap">
                                    <span class="text-xs font-normal text-muted">{{
                                        format.date(exam.exam_date)
                                    }}</span>
                                    <WeightButton
                                        :weight="exam.weight"
                                        :exam="exam.title"
                                        :read-only="readOnly"
                                        @change="(weight) => changeWeight(exam, weight)"
                                    />
                                </span>
                            </div>
                        </th>
                        <th class="text-end whitespace-nowrap text-highlighted">
                            <span class="inline-flex items-center gap-1">
                                {{ t("gradebook.module") }}
                                <UButton
                                    icon="i-lucide-copy"
                                    color="neutral"
                                    variant="ghost"
                                    size="xs"
                                    :aria-label="t('gradebook.copy')"
                                    :title="t('gradebook.copy')"
                                    data-copy
                                    @click="copyMarks"
                                />
                            </span>
                        </th>
                    </tr>
                </thead>
                <tbody>
                    <tr
                        v-for="(row, index) in rows"
                        :key="row.student.id"
                        class="*:border-default *:px-3 *:py-2"
                        :class="{ '*:border-b': index < rows.length - 1 }"
                        :data-row="row.student.id"
                    >
                        <th
                            class="sticky left-0 z-10 bg-default text-start font-medium whitespace-nowrap"
                            :class="row.left ? 'text-muted' : 'text-highlighted'"
                        >
                            <NameButton
                                :name="`${row.student.last_name} ${row.student.first_name}`"
                                @click="shown = row.student.id"
                            />
                            <UBadge
                                v-if="row.left"
                                :label="t('students.leftBadge')"
                                color="neutral"
                                variant="subtle"
                                size="sm"
                                class="ms-1"
                            />
                        </th>
                        <td
                            v-for="exam in exams"
                            :key="exam.id"
                            class="text-end"
                            :class="{ 'opacity-55': row.left || exam.weight === 0 }"
                        >
                            <MarkBadge
                                v-if="markOf(row, exam) !== undefined"
                                :mark="markOf(row, exam) ?? 0"
                                :provisional="provisional.has(exam.id)"
                            />
                            <span v-else-if="exam.state !== 'open'" class="text-muted">–</span>
                        </td>
                        <td
                            class="text-end whitespace-nowrap"
                            :class="{ 'opacity-55': row.left }"
                            data-module
                        >
                            <span
                                v-if="row.missing > 0"
                                class="me-2 text-xs text-warning"
                                data-missing
                                >{{
                                    t("reviewTable.missing", { n: row.missing }, row.missing)
                                }}</span
                            >
                            <template v-if="row.module">
                                <span class="me-2 text-xs text-muted" data-average>{{
                                    row.module.average.toFixed(2)
                                }}</span>
                                <MarkBadge
                                    :mark="row.module.mark"
                                    :digits="1"
                                    :provisional="moduleProvisional(row)"
                                />
                            </template>
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>
        <p
            v-if="rows.length > 0 && provisional.size > 0"
            class="flex items-center gap-2 text-xs text-muted"
            data-legend
        >
            <span class="inline-block h-4 w-6 rounded-sm border-2 border-dashed border-accented" />
            {{ t("gradebook.provisional") }}
        </p>
        <StudentPanel
            v-model="shown"
            :order="rows.map((row) => row.student.id)"
            @changed="gradebook.reload"
        />
    </section>
</template>
