<script setup lang="ts">
/**
 * Upload the teacher's points of an evaluation exam: choose (or drop) the filled-in CSV file;
 * TRACE reads it and matches each row to a student of the class by name. Problems in the file
 * are listed (fix it and choose it again); otherwise each row shows its student, unsure ones
 * in yellow, to check or change before "Save". Rows without a student aren't saved. Closes
 * with the saved points, or nothing.
 */
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import {
    POINTS_FILE_ACCEPT,
    readPointsFile,
    saveReferencePoints,
    type PointsFile,
    type PointsFileProblem,
    type StudentPoints,
} from "@/api/evaluation";
import type { Student } from "@/api/students";
import StudentPicker from "@/components/StudentPicker.vue";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";
import { studentName, type StudentOption } from "@/matching";

const props = defineProps<{
    examId: number;
    /** The exam's class, also those who left (a past exam may have them). */
    students: Student[];
    /** The exercises' headings in the file ("1", "A 1"), by exercise id. */
    headings: Map<number, string>;
}>();
const emit = defineEmits<{ close: [saved?: StudentPoints[]] }>();
const { t } = useI18n();
const format = useFormat();

const read = ref<PointsFile>();
const fileName = ref<string>("");
/** Each row's student (by line), as matched or picked; null: not saved. */
const chosen = ref<Map<number, number | null>>(new Map());
const error = ref<string>();
const busy = ref<boolean>(false);

const options = computed<StudentOption[]>(() => {
    const all: StudentOption[] = props.students.map((s) => ({
        value: s.id,
        label: studentName(s),
        left: s.left_at !== null,
        elsewhere: null,
    }));
    return [...all.filter((o) => !o.left), ...all.filter((o) => o.left)];
});

async function readFile(file: File): Promise<void> {
    busy.value = true;
    error.value = undefined;
    try {
        const found: PointsFile = await readPointsFile(props.examId, file);
        read.value = found;
        fileName.value = file.name;
        chosen.value = new Map(found.rows.map((row) => [row.line, row.student_id]));
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    } finally {
        busy.value = false;
    }
}

const chooser = useTemplateRef<HTMLInputElement>("chooser");
const dropping = ref<boolean>(false);

function picked(event: Event): void {
    if (event.target instanceof HTMLInputElement) {
        const file: File | undefined = event.target.files?.[0];
        event.target.value = ""; // the same file can be chosen again after fixing it
        if (file) {
            void readFile(file);
        }
    }
}

function dragOver(event: DragEvent): void {
    if (draggingFiles(event)) {
        event.preventDefault();
        dropping.value = true;
    }
}

function drop(event: DragEvent): void {
    dropping.value = false;
    const file: File | undefined = event.dataTransfer?.files[0];
    if (draggingFiles(event) && file) {
        event.preventDefault();
        void readFile(file);
    }
}

/** A student goes to one row only: picking them for this row takes them from another. */
function pick(line: number, studentId: number | null): void {
    const next = new Map(chosen.value);
    if (studentId !== null) {
        for (const [other, id] of next) {
            if (id === studentId) {
                next.set(other, null);
            }
        }
    }
    next.set(line, studentId);
    chosen.value = next;
}

/** Marked to check: TRACE wasn't sure, and the teacher hasn't picked another. */
function unsure(line: number): boolean {
    const row = read.value?.rows.find((r) => r.line === line);
    return row !== undefined && !row.sure && chosen.value.get(line) === row.student_id;
}

function pointsText(points: Record<string, number>): string {
    return Object.entries(points)
        .map(([id, value]) => `${props.headings.get(Number(id)) ?? id}: ${format.points(value)}`)
        .join(" · ");
}

function problemText(problem: PointsFileProblem): string {
    return t(`evaluation.problems.${problem.reason}`, {
        column: problem.column ?? "",
        text: problem.text,
    });
}

const toSave = computed<number>(
    () => [...chosen.value.values()].filter((id) => id !== null).length,
);
const skipped = computed<number>(() => (read.value?.rows.length ?? 0) - toSave.value);
const canSave = computed<boolean>(
    () => read.value !== undefined && read.value.problems.length === 0 && toSave.value > 0,
);

async function save(): Promise<void> {
    if (!canSave.value || !read.value || busy.value) {
        return;
    }
    busy.value = true;
    error.value = undefined;
    try {
        const students = read.value.rows.flatMap((row) => {
            const id: number | null | undefined = chosen.value.get(row.line);
            return id === null || id === undefined ? [] : [{ student_id: id, points: row.points }];
        });
        emit("close", await saveReferencePoints(props.examId, students));
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    } finally {
        busy.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('evaluation.uploadTitle')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-3xl' }"
    >
        <template #body>
            <div class="flex flex-col gap-4">
                <div
                    class="flex flex-wrap items-center justify-center gap-3 rounded-xl border border-dashed p-4 text-sm transition-colors"
                    :class="
                        dropping
                            ? 'border-primary bg-primary/5 ring-2 ring-primary/30'
                            : 'border-accented'
                    "
                    data-drop-area
                    @dragover="dragOver"
                    @dragleave="dropping = false"
                    @drop="drop"
                >
                    <UIcon name="i-lucide-file-spreadsheet" class="size-5 text-dimmed" />
                    <span v-if="read" class="font-medium text-highlighted">{{ fileName }}</span>
                    <span v-else class="text-muted">{{ t("evaluation.fileHint") }}</span>
                    <UButton
                        :label="read ? t('evaluation.chooseOther') : t('evaluation.choose')"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        :loading="busy && !read"
                        @click="chooser?.click()"
                    />
                    <input
                        ref="chooser"
                        type="file"
                        :accept="POINTS_FILE_ACCEPT"
                        class="hidden"
                        data-chooser
                        @change="picked"
                    />
                </div>

                <template v-if="read">
                    <UAlert
                        v-if="read.problems.length > 0"
                        color="error"
                        variant="subtle"
                        icon="i-lucide-circle-alert"
                        :title="t('evaluation.fixFile')"
                        data-file-problems
                    >
                        <template #description>
                            <ul class="mt-1 flex flex-col gap-0.5">
                                <li
                                    v-for="problem in read.problems"
                                    :key="`${problem.line}-${problem.column}`"
                                >
                                    <span class="tabular-nums">
                                        {{ t("evaluation.line", { n: problem.line }) }}:
                                    </span>
                                    {{ problemText(problem) }}
                                </li>
                            </ul>
                        </template>
                    </UAlert>
                    <template v-else>
                        <p v-if="read.missing.length > 0" class="text-sm text-warning" data-missing>
                            {{ t("evaluation.missing", { list: read.missing.join(", ") }) }}
                        </p>
                        <p v-if="read.ignored.length > 0" class="text-sm text-muted" data-ignored>
                            {{ t("evaluation.ignored", { list: read.ignored.join(", ") }) }}
                        </p>
                        <ul
                            class="flex max-h-[50vh] flex-col divide-y divide-default overflow-y-auto"
                        >
                            <li
                                v-for="row in read.rows"
                                :key="row.line"
                                class="grid items-center gap-x-4 gap-y-1 py-2 sm:grid-cols-[minmax(0,1fr)_16rem]"
                                :data-row="row.line"
                            >
                                <div class="min-w-0">
                                    <p class="truncate font-medium text-highlighted">
                                        {{ row.name }}
                                    </p>
                                    <p class="truncate text-xs text-muted">
                                        {{ pointsText(row.points) }}
                                    </p>
                                </div>
                                <div class="flex items-center gap-1">
                                    <StudentPicker
                                        class="min-w-0 flex-1"
                                        :class="
                                            unsure(row.line)
                                                ? 'rounded-md ring-2 ring-warning/60'
                                                : ''
                                        "
                                        :options="options"
                                        :model-value="chosen.get(row.line) ?? null"
                                        :label="t('evaluation.studentOf', { name: row.name })"
                                        @pick="pick(row.line, $event)"
                                    />
                                    <UButton
                                        v-if="chosen.get(row.line) != null"
                                        icon="i-lucide-x"
                                        color="neutral"
                                        variant="ghost"
                                        size="xs"
                                        :aria-label="t('evaluation.skipRow')"
                                        :title="t('evaluation.skipRow')"
                                        @click="pick(row.line, null)"
                                    />
                                </div>
                            </li>
                        </ul>
                        <p v-if="skipped > 0" class="text-sm text-warning" data-skipped>
                            {{ t("evaluation.skipped", { n: skipped }, skipped) }}
                        </p>
                    </template>
                </template>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </div>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    :label="t('evaluation.save', { n: toSave }, toSave)"
                    :loading="busy && read !== undefined"
                    :disabled="!canSave"
                    data-save-points
                    @click="save"
                />
            </div>
        </template>
    </UModal>
</template>
