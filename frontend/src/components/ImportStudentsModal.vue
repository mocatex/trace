<script setup lang="ts">
import { watchDebounced } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { importStudents, type StudentImport } from "@/api/students";
import { errorMessage } from "@/i18n";

/**
 * Paste a list of students into class `classId`: "Lastname, Firstname" per line, or rows
 * copied from Excel or Numbers. While you type, the backend reads the list without saving
 * (a dry run) and the preview shows what would happen. Closes with how many were added.
 */
const props = defineProps<{ classId: number }>();
const emit = defineEmits<{ close: [created?: number] }>();

const { t } = useI18n();

const text = ref<string>("");
/** The preview, and the text it belongs to (while they differ, a new one is on its way). */
const preview = ref<StudentImport>();
const previewOf = ref<string>("");
const error = ref<string>();
const saving = ref<boolean>(false);
/** Answers can arrive out of order; only the newest request may set the preview. */
let latest = 0;

watchDebounced(
    text,
    async (current: string) => {
        const request: number = ++latest;
        if (current.trim() === "") {
            preview.value = undefined;
            previewOf.value = current;
            error.value = undefined;
            return;
        }
        try {
            const answer: StudentImport = await importStudents(props.classId, current, true);
            if (request === latest) {
                preview.value = answer;
                previewOf.value = current;
                error.value = undefined;
            }
        } catch (caught: unknown) {
            if (request === latest) {
                error.value = errorMessage(caught);
            }
        }
    },
    { debounce: 300 },
);

const upToDate = computed<boolean>(() => previewOf.value === text.value);
const count = computed<number>(() => preview.value?.students.length ?? 0);

async function save(): Promise<void> {
    if (!upToDate.value || count.value === 0) {
        return;
    }
    saving.value = true;
    try {
        const result: StudentImport = await importStudents(props.classId, text.value, false);
        emit("close", result.created);
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('students.import')"
        :description="t('students.importHint')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-5xl' }"
    >
        <template #body>
            <div class="grid gap-6 md:grid-cols-2">
                <UFormField :label="t('students.importList')">
                    <UTextarea
                        v-model="text"
                        :rows="14"
                        :maxlength="50000"
                        autofocus
                        :placeholder="'Müller, Anna\nKeller, Ben\nRossi, Luca'"
                        class="w-full"
                        :ui="{ base: 'font-mono text-sm' }"
                    />
                </UFormField>

                <div class="flex min-w-0 flex-col gap-4" aria-live="polite">
                    <div class="flex items-center gap-2 text-sm font-medium text-highlighted">
                        {{ t("students.preview") }}
                        <UIcon
                            v-if="!upToDate"
                            name="i-lucide-loader-circle"
                            class="size-4 animate-spin text-muted"
                        />
                    </div>
                    <UAlert v-if="error" color="error" variant="subtle" :title="error" />
                    <p v-else-if="!preview" class="text-sm text-muted">
                        {{ t("students.previewEmpty") }}
                    </p>
                    <template v-else>
                        <div v-if="preview.students.length">
                            <p class="mb-1.5 flex items-center gap-1.5 text-sm text-success">
                                <UIcon name="i-lucide-user-plus" class="size-4" />
                                {{ t("students.willAdd", count) }}
                            </p>
                            <ul
                                class="max-h-64 divide-y divide-default overflow-y-auto rounded-lg border border-default text-sm"
                            >
                                <li
                                    v-for="student in preview.students"
                                    :key="student.line"
                                    class="flex items-baseline gap-3 px-3 py-1.5"
                                >
                                    <span class="w-6 shrink-0 text-end text-xs text-dimmed">
                                        {{ student.line }}
                                    </span>
                                    <span class="min-w-0 flex-1 truncate">
                                        <span class="font-medium text-highlighted">
                                            {{ student.last_name }}</span
                                        >, {{ student.first_name }}
                                    </span>
                                </li>
                            </ul>
                        </div>
                        <div v-if="preview.problems.length">
                            <p class="mb-1.5 flex items-center gap-1.5 text-sm text-warning">
                                <UIcon name="i-lucide-triangle-alert" class="size-4" />
                                {{ t("students.willSkip", preview.problems.length) }}
                            </p>
                            <ul
                                class="max-h-48 divide-y divide-default overflow-y-auto rounded-lg border border-default text-sm"
                            >
                                <li
                                    v-for="problem in preview.problems"
                                    :key="problem.line"
                                    class="flex items-baseline gap-3 px-3 py-1.5"
                                >
                                    <span class="w-6 shrink-0 text-end text-xs text-dimmed">
                                        {{ problem.line }}
                                    </span>
                                    <span class="min-w-0 flex-1 truncate font-mono text-xs">
                                        {{ problem.text }}
                                    </span>
                                    <span class="shrink-0 text-muted">
                                        {{ t(`students.problem.${problem.reason}`) }}
                                    </span>
                                </li>
                            </ul>
                        </div>
                    </template>
                </div>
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
                    icon="i-lucide-user-plus"
                    :label="t('students.addN', count)"
                    :loading="saving"
                    :disabled="!upToDate || count === 0"
                    @click="save"
                />
            </div>
        </template>
    </UModal>
</template>
