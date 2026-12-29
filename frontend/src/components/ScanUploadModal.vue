<script setup lang="ts">
/**
 * Upload scans: the PDF files (chosen, or dropped on the dialog or on the Scans step), what is
 * in them (a class stack, or one PDF per student), their variant (exams with variants) and,
 * while the exam has no upload (the first, or all deleted), how many pages one copy has. Closes with the exam's scans after
 * the upload, or nothing.
 */
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { PDF_TYPE, uploadScans, type Scans, type UploadInput, type UploadKind } from "@/api/scans";
import InfoLabel from "@/components/InfoLabel.vue";
import PointsInput from "@/components/PointsInput.vue";
import { useFewerPages } from "@/composables/useFewerPages";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { errorMessage } from "@/i18n";
import { isPdf, MAX_PAGES_PER_COPY, suggestedKind, validPagesPerCopy } from "@/scans";

const props = defineProps<{
    examId: number;
    /** The variants, if the exam has some; empty for a class exam. */
    variants: { id: number; label: string }[];
    /** No upload yet (the first, or all deleted): pages per copy are asked, and required. */
    askPagesPerCopy: boolean;
    /** The exam's pages per copy so far, to start with; null before its first upload. */
    pagesPerCopy: number | null;
    /** Files dropped on the Scans step. */
    files?: File[];
    /** A late scan: this version (a form's id) and "one PDF per student" are chosen already. */
    lateForm?: number;
}>();
const emit = defineEmits<{ close: [scans?: Scans] }>();
const { t } = useI18n();
const fewerPages = useFewerPages();

/** Each PDF once, also when it's dropped twice. */
function withoutDoubles(list: File[]): File[] {
    const seen = new Set<string>();
    return list.filter((file) => {
        const key = `${file.name}|${String(file.size)}|${String(file.lastModified)}`;
        return !seen.has(key) && Boolean(seen.add(key));
    });
}

const files = ref<File[]>(withoutDoubles((props.files ?? []).filter(isPdf)));
/** Shown when some of the files aren't PDFs (they are left out). */
const notPdf = ref<boolean>((props.files ?? []).some((file) => !isPdf(file)));
const kind = ref<UploadKind>(props.lateForm ? "per_student" : suggestedKind(files.value));
/** A variant's id as text, or "mixed"; unset until chosen, so no stack gets a wrong one. */
const variant = ref<string | undefined>(
    props.variants.some((v) => v.id === props.lateForm) ? String(props.lateForm) : undefined,
);
const pagesPerCopy = ref<number | null>(props.pagesPerCopy);
const error = ref<string>();
const saving = ref<boolean>(false);

function add(list: File[]): void {
    notPdf.value = list.some((file) => !isPdf(file));
    const before: number = files.value.length;
    files.value = withoutDoubles([...files.value, ...list.filter(isPdf)]);
    if (before === 0 && props.lateForm === undefined) {
        kind.value = suggestedKind(files.value);
    }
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

const kinds = computed(() => [
    { value: "stack", label: t("scans.modal.stack"), description: t("scans.modal.stackHint") },
    {
        value: "per_student",
        label: t("scans.modal.perStudent"),
        description: t("scans.modal.perStudentHint"),
    },
    // The author's digital exams (spec §4.2): shown, but not possible yet.
    {
        value: "digital",
        label: t("scans.modal.digital"),
        description: t("scans.modal.digitalHint"),
        disabled: true,
    },
]);

const variantChoices = computed(() => [
    ...props.variants.map((v) => ({
        value: String(v.id),
        label: t("scans.modal.variantLabel", { label: v.label }),
    })),
    { value: "mixed", label: t("scans.modal.mixed") },
]);

function megabytes(bytes: number): string {
    return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

const pagesValid = computed<boolean>(
    () => !props.askPagesPerCopy || validPagesPerCopy(pagesPerCopy.value),
);
const complete = computed<boolean>(
    () =>
        files.value.length > 0 &&
        (props.variants.length === 0 || variant.value !== undefined) &&
        pagesValid.value,
);

async function upload(): Promise<void> {
    if (!complete.value || saving.value) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    try {
        const perCopy: number | null = props.askPagesPerCopy ? pagesPerCopy.value : null;
        const input: UploadInput = {
            files: files.value,
            kind: kind.value,
            formId:
                variant.value === undefined || variant.value === "mixed"
                    ? null
                    : Number(variant.value),
            pagesPerCopy: perCopy,
        };
        const scans: Scans | undefined =
            perCopy === null
                ? await uploadScans(props.examId, input)
                : await fewerPages(perCopy, (dropRegions) =>
                      uploadScans(props.examId, { ...input, dropRegions }),
                  );
        if (scans !== undefined) {
            emit("close", scans);
        }
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "A file isn't a readable PDF …"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('scans.modal.title')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-3xl' }"
    >
        <template #body>
            <form id="scan-upload-form" class="flex flex-col gap-6" @submit.prevent="upload">
                <UFormField :label="t('scans.modal.files')" required>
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
                                :key="`${file.name}-${String(file.size)}-${String(file.lastModified)}`"
                                class="flex items-center gap-2.5 rounded-lg bg-elevated/60 py-1.5 ps-3 pe-1.5"
                            >
                                <UIcon
                                    name="i-lucide-file-text"
                                    class="size-4 shrink-0 text-muted"
                                />
                                <span class="min-w-0 flex-1 truncate text-sm text-highlighted">{{
                                    file.name
                                }}</span>
                                <span class="shrink-0 text-xs text-muted tabular-nums">{{
                                    megabytes(file.size)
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
                            <span class="text-muted">{{ t("scans.modal.filesHint") }}</span>
                            <UButton
                                :label="t('scans.modal.choose')"
                                color="neutral"
                                variant="outline"
                                size="sm"
                                @click="chooser?.click()"
                            />
                        </div>
                        <input
                            ref="chooser"
                            type="file"
                            :accept="`${PDF_TYPE},.pdf`"
                            multiple
                            class="hidden"
                            @change="chosen"
                        />
                    </div>
                    <p v-if="notPdf" class="mt-2 text-sm text-warning">
                        {{ t("scans.onlyPdf") }}
                    </p>
                </UFormField>

                <UFormField :label="t('scans.modal.kind')" required>
                    <URadioGroup
                        v-model="kind"
                        :items="kinds"
                        variant="card"
                        orientation="horizontal"
                        :ui="{ fieldset: 'grid gap-3 sm:grid-cols-3', item: 'w-full' }"
                    />
                </UFormField>

                <UFormField v-if="variants.length > 0" required>
                    <template #label>
                        <InfoLabel
                            :label="t('scans.modal.variant')"
                            :info="t('scans.modal.variantHint')"
                        />
                    </template>
                    <URadioGroup
                        v-model="variant"
                        :items="variantChoices"
                        orientation="horizontal"
                        :ui="{ fieldset: 'flex flex-wrap gap-x-6 gap-y-2' }"
                    />
                </UFormField>

                <UFormField v-if="askPagesPerCopy" required>
                    <template #label>
                        <InfoLabel
                            :label="t('scans.modal.pagesPerCopy')"
                            :info="t('scans.modal.pagesPerCopyHint')"
                        />
                    </template>
                    <PointsInput
                        v-model="pagesPerCopy"
                        :step="1"
                        :min="1"
                        :max="MAX_PAGES_PER_COPY"
                        placeholder="3"
                    />
                </UFormField>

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
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    type="submit"
                    form="scan-upload-form"
                    icon="i-lucide-upload"
                    :label="
                        files.length === 0
                            ? t('scans.upload')
                            : t('scans.modal.submit', { n: files.length }, files.length)
                    "
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
