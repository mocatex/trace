<script setup lang="ts">
import { computed, onMounted, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { fetchCourses, type Course } from "@/api/courses";
import { EXAM_FILE_ACCEPT, importExamFile, type Exam } from "@/api/exams";
import { errorMessage } from "@/i18n";

/**
 * Import a TRACE exam file (`.trace.zip`) as a new exam in setup: into `courseId`, or into
 * a course chosen here (Exams page). Everything in the file arrives, rubrics as drafts; the
 * code is suggested for the course. Closes with the new exam, or nothing.
 */
const props = defineProps<{ courseId?: number }>();
const emit = defineEmits<{ close: [saved?: Exam] }>();

const { t } = useI18n();

const courseId = ref<number | undefined>(props.courseId);
const file = ref<File>();
const courses = ref<Course[]>([]);
const error = ref<string>();
const saving = ref<boolean>(false);
const dropping = ref<boolean>(false);
const chooser = useTemplateRef<HTMLInputElement>("chooser");

onMounted(async () => {
    if (props.courseId !== undefined) {
        return;
    }
    try {
        courses.value = await fetchCourses(false);
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    }
});

/** Courses whose module is active too: exams can be created there. */
const courseChoices = computed(() =>
    courses.value
        .filter((c) => !c.module.archived_at)
        .map((c) => ({
            label: `${c.module.code} · ${c.school_class.name} · ${c.term}`,
            description: c.module.name ?? undefined,
            value: c.id,
        })),
);

function take(files: FileList | null | undefined): void {
    const [first] = files ?? [];
    if (first) {
        file.value = first;
        error.value = undefined;
    }
}

function chosen(event: Event): void {
    const input = event.target as HTMLInputElement;
    take(input.files);
    input.value = ""; // the same file can be chosen again
}

function dragOver(event: DragEvent): void {
    event.preventDefault();
    dropping.value = true;
}

function drop(event: DragEvent): void {
    event.preventDefault();
    dropping.value = false;
    take(event.dataTransfer?.files);
}

async function save(): Promise<void> {
    if (courseId.value === undefined || !file.value) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    try {
        emit("close", await importExamFile(courseId.value, file.value));
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This isn't a TRACE exam file"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('examFile.importTitle')"
        :description="t('examFile.importHint')"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="exam-file-form" class="flex flex-col gap-4" @submit.prevent="save">
                <UFormField v-if="props.courseId === undefined" :label="t('exams.course')">
                    <USelectMenu
                        v-model="courseId"
                        :items="courseChoices"
                        value-key="value"
                        class="w-full"
                        data-course
                    />
                </UFormField>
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
                    <UIcon name="i-lucide-file-archive" class="size-5 text-dimmed" />
                    <span
                        v-if="file"
                        class="min-w-0 truncate font-medium text-highlighted"
                        data-file
                        >{{ file.name }}</span
                    >
                    <span v-else class="text-muted">{{ t("examFile.dropHint") }}</span>
                    <UButton
                        :label="file ? t('examFile.chooseOther') : t('examFile.choose')"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        @click="chooser?.click()"
                    />
                    <input
                        ref="chooser"
                        type="file"
                        :accept="EXAM_FILE_ACCEPT"
                        class="hidden"
                        data-chooser
                        @change="chosen"
                    />
                </div>
                <UAlert
                    v-if="error"
                    color="error"
                    variant="subtle"
                    icon="i-lucide-circle-alert"
                    :title="error"
                />
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    :label="t('common.cancel')"
                    color="neutral"
                    variant="ghost"
                    @click="emit('close')"
                />
                <UButton
                    type="submit"
                    form="exam-file-form"
                    icon="i-lucide-file-input"
                    :label="t('examFile.import')"
                    :loading="saving"
                    :disabled="courseId === undefined || !file"
                    data-import
                />
            </div>
        </template>
    </UModal>
</template>
