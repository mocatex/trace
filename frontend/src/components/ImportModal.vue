<script setup lang="ts">
/**
 * Import exercises with AI: the blank exam material (chosen, or dropped on the dialog), then
 * "Start import". Closes with the started import, or nothing.
 */
import { ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { IMPORT_ACCEPT, startImport, type ExamImport } from "@/api/imports";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    formId: number;
    /** The variant's label on an exam with variants; null on a class exam. */
    variantLabel: string | null;
}>();
const emit = defineEmits<{ close: [started?: ExamImport] }>();
const { t } = useI18n();

const files = ref<File[]>([]);
const error = ref<string>();
const saving = ref<boolean>(false);

/** Each file once, also when it's dropped twice. */
function add(list: File[]): void {
    const seen = new Set<string>(files.value.map(key));
    files.value = [
        ...files.value,
        ...list.filter((file) => !seen.has(key(file)) && seen.add(key(file))),
    ];
}

function key(file: File): string {
    return `${file.name}|${String(file.size)}|${String(file.lastModified)}`;
}

function remove(index: number): void {
    files.value = files.value.filter((_, i) => i !== index);
}

const chooser = useTemplateRef<HTMLInputElement>("chooser");
const dropping = ref<boolean>(false);

function chosen(event: Event): void {
    if (event.target instanceof HTMLInputElement) {
        add(Array.from(event.target.files ?? []));
        event.target.value = ""; // the same file can be chosen again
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
    if (draggingFiles(event)) {
        event.preventDefault();
        add(Array.from(event.dataTransfer?.files ?? []));
    }
}

function size(bytes: number): string {
    return bytes < 1_000_000
        ? `${String(Math.max(1, Math.round(bytes / 1000)))} KB`
        : `${(bytes / 1_000_000).toFixed(1)} MB`;
}

const ICONS: Record<string, string> = {
    pdf: "i-lucide-file-text",
    png: "i-lucide-image",
    jpg: "i-lucide-image",
    jpeg: "i-lucide-image",
    webp: "i-lucide-image",
    docx: "i-lucide-file-type",
};

function icon(file: File): string {
    return ICONS[file.name.split(".").pop()?.toLowerCase() ?? ""] ?? "i-lucide-file-code";
}

/** A file's problem names the file (the backend's message starts with it). */
function problem(caught: unknown): string {
    const text: string = errorMessage(caught);
    if (caught instanceof ApiError && caught.code.startsWith("import_file_")) {
        const name: string | undefined = caught.message.split(": ")[0];
        return name && name !== caught.message ? `${name}: ${text}` : text;
    }
    return text;
}

async function start(): Promise<void> {
    if (files.value.length === 0 || saving.value) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    try {
        emit("close", await startImport(props.formId, files.value));
    } catch (caught: unknown) {
        error.value = problem(caught);
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('imports.title')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-2xl' }"
    >
        <template #body>
            <form id="import-form" class="flex flex-col gap-4" @submit.prevent="start">
                <p class="text-sm text-muted">{{ t("imports.what") }}</p>
                <div
                    class="flex flex-col gap-3 rounded-xl border border-dashed p-4 transition-colors"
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
                    <ul
                        v-if="files.length > 0"
                        class="flex max-h-56 flex-col gap-1 overflow-y-auto"
                    >
                        <li
                            v-for="(file, index) in files"
                            :key="key(file)"
                            class="flex items-center gap-2.5 rounded-lg bg-elevated/60 py-1.5 ps-3 pe-1.5"
                        >
                            <UIcon :name="icon(file)" class="size-4 shrink-0 text-muted" />
                            <span class="min-w-0 flex-1 truncate text-sm text-highlighted">{{
                                file.name
                            }}</span>
                            <span class="shrink-0 text-xs text-muted tabular-nums">{{
                                size(file.size)
                            }}</span>
                            <UButton
                                icon="i-lucide-x"
                                color="neutral"
                                variant="ghost"
                                size="xs"
                                :aria-label="t('common.delete')"
                                @click="remove(index)"
                            />
                        </li>
                    </ul>
                    <div class="flex flex-wrap items-center justify-center gap-3 py-1 text-sm">
                        <UIcon name="i-lucide-file-up" class="size-5 text-dimmed" />
                        <span class="text-muted">{{ t("imports.filesHint") }}</span>
                        <UButton
                            :label="t('imports.choose')"
                            color="neutral"
                            variant="outline"
                            size="sm"
                            @click="chooser?.click()"
                        />
                    </div>
                    <input
                        ref="chooser"
                        type="file"
                        :accept="IMPORT_ACCEPT"
                        multiple
                        class="hidden"
                        data-chooser
                        @change="chosen"
                    />
                </div>
                <p class="flex items-start gap-2 text-sm text-muted">
                    <UIcon
                        name="i-lucide-shield-alert"
                        class="mt-0.5 size-4 shrink-0 text-warning"
                    />
                    <span>
                        {{ t("imports.blankOnly") }}
                        {{
                            variantLabel === null
                                ? t("imports.intoClassExam")
                                : t("imports.into", { label: variantLabel })
                        }}
                    </span>
                </p>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </form>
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
                    type="submit"
                    form="import-form"
                    icon="i-lucide-sparkles"
                    :label="t('imports.start')"
                    :loading="saving"
                    :disabled="files.length === 0"
                />
            </div>
        </template>
    </UModal>
</template>
