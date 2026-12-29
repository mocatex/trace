<script setup lang="ts">
/**
 * Import what students handed in to contest exercises: drop or choose their files, or paste the
 * text version. A line per file says what became of it; a late one waits for the teacher's
 * decision there.
 */
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { importVetoes, type ImportResult, type Vetoes, type VetoText } from "@/api/vetoes";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    examId: number;
    /** One line, once there is something to work with below. */
    compact: boolean;
}>();
const emit = defineEmits<{ imported: [vetoes: Vetoes] }>();
const { t } = useI18n();
const format = useFormat();

/** Far more than a report's form can make; the backend refuses longer texts. */
const MAX_LENGTH = 500_000;

/** A file of the last import with its result. */
interface Line {
    key: number;
    file: VetoText;
    result: ImportResult;
}
const lines = ref<Line[]>([]);
let lastKey = 0;

const busy = ref<boolean>(false);
const error = ref<string>();

/** The results, or undefined if nothing could be imported (then `error` says why). */
async function run(files: VetoText[]): Promise<ImportResult[] | undefined> {
    busy.value = true;
    error.value = undefined;
    try {
        const { results, ...vetoes } = await importVetoes(props.examId, files);
        emit("imported", vetoes);
        return results;
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
        return undefined;
    } finally {
        busy.value = false;
    }
}

async function add(files: VetoText[]): Promise<boolean> {
    if (files.length === 0 || busy.value) {
        return false;
    }
    const results = await run(files);
    if (!results) {
        return false;
    }
    lines.value = files.flatMap((file, index) => {
        const result = results[index];
        return result ? [{ key: ++lastKey, file, result }] : [];
    });
    return true;
}

async function addFiles(files: File[]): Promise<void> {
    await add(
        await Promise.all(
            files.map(async (file) => ({
                name: file.name,
                text: file.size > MAX_LENGTH ? "" : await file.text(),
                accept_late: false,
            })),
        ),
    );
}

/** The late file counts after all. */
async function accept(line: Line): Promise<void> {
    const results = await run([{ ...line.file, accept_late: true }]);
    const result = results?.[0];
    if (result) {
        lines.value = lines.value.map((other) =>
            other.key === line.key ? { ...other, result } : other,
        );
    }
}

function dismiss(line: Line): void {
    lines.value = lines.value.filter((other) => other.key !== line.key);
}

const chooser = useTemplateRef<HTMLInputElement>("chooser");
const dropping = ref<boolean>(false);

function picked(event: Event): void {
    if (event.target instanceof HTMLInputElement) {
        const files = Array.from(event.target.files ?? []);
        event.target.value = ""; // the same file can be chosen again
        void addFiles(files);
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
        void addFiles(Array.from(event.dataTransfer?.files ?? []));
    }
}

const pasting = ref<boolean>(false);
const pasted = ref<string>("");

async function addPasted(): Promise<void> {
    if (await add([{ name: "", text: pasted.value, accept_late: false }])) {
        pasted.value = "";
        pasting.value = false;
    }
}

const LOOK = {
    good: { icon: "i-lucide-check", color: "text-success" },
    open: { icon: "i-lucide-clock", color: "text-warning" },
    quiet: { icon: "i-lucide-minus", color: "text-muted" },
    bad: { icon: "i-lucide-circle-alert", color: "text-error" },
} as const;

function look(result: ImportResult): (typeof LOOK)[keyof typeof LOOK] {
    switch (result.outcome) {
        case "imported":
            return LOOK.good;
        case "late":
            return LOOK.open;
        case "nothing_new":
            return LOOK.quiet;
        default:
            return LOOK.bad;
    }
}

function changesOf({ added, changed }: ImportResult): string {
    return [
        ...(added > 0 ? [t("contested.added", { n: added }, added)] : []),
        ...(changed > 0 ? [t("contested.changed", { n: changed }, changed)] : []),
    ].join(", ");
}

function textOf(result: ImportResult): string {
    switch (result.outcome) {
        case "imported":
            return changesOf(result);
        case "late":
            return t("contested.lateFile", {
                what: changesOf(result),
                filed: result.filed_on ? format.date(result.filed_on) : "",
                deadline: result.deadline ? format.date(result.deadline) : "",
            });
        default:
            return t(`contested.outcomes.${result.outcome}`, { exam: result.exam_code ?? "" });
    }
}

const shown = computed(() =>
    lines.value.map((line) => ({
        line,
        look: look(line.result),
        title: line.file.name || t("contested.pastedText"),
        text: textOf(line.result),
    })),
);
</script>

<template>
    <section class="flex flex-col gap-3">
        <div
            class="flex items-center gap-3 rounded-xl border border-dashed transition-colors"
            :class="[
                compact
                    ? 'flex-wrap justify-between px-4 py-2.5 text-sm'
                    : 'flex-col px-6 py-6 text-center',
                dropping ? 'border-primary bg-primary/5 ring-2 ring-primary/30' : 'border-accented',
            ]"
            :data-compact="compact"
            data-drop-area
            @dragover="dragOver"
            @dragleave="dropping = false"
            @drop="drop"
        >
            <p class="text-muted">{{ t("contested.dropHint") }}</p>
            <div class="flex flex-wrap justify-center gap-2">
                <UButton
                    icon="i-lucide-file-input"
                    :color="compact ? 'neutral' : 'primary'"
                    :variant="compact ? 'outline' : 'solid'"
                    :size="compact ? 'sm' : 'md'"
                    :label="t('contested.choose')"
                    :loading="busy"
                    @click="chooser?.click()"
                />
                <UButton
                    icon="i-lucide-clipboard-paste"
                    color="neutral"
                    :variant="compact ? 'ghost' : 'outline'"
                    :size="compact ? 'sm' : 'md'"
                    :label="t('contested.paste')"
                    :aria-expanded="pasting"
                    data-paste
                    @click="pasting = !pasting"
                />
            </div>
            <input
                ref="chooser"
                type="file"
                accept=".json,.txt,application/json,text/plain"
                multiple
                class="hidden"
                data-chooser
                @change="picked"
            />
            <div
                v-if="pasting"
                class="flex w-full flex-col items-end gap-2"
                :class="{ 'max-w-2xl': !compact }"
            >
                <UTextarea
                    v-model="pasted"
                    :rows="5"
                    :maxlength="MAX_LENGTH"
                    :placeholder="t('contested.pasteHint')"
                    :aria-label="t('contested.pasteHint')"
                    class="w-full"
                    :ui="{ base: 'font-mono text-xs' }"
                    autofocus
                    data-pasted
                />
                <UButton
                    size="sm"
                    :label="t('contested.import')"
                    :disabled="pasted.trim() === '' || busy"
                    data-import-pasted
                    @click="addPasted"
                />
            </div>
        </div>

        <UAlert
            v-if="error"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="error"
        />

        <ul
            v-if="shown.length > 0"
            class="flex flex-col divide-y divide-default rounded-lg bg-elevated/50 px-4"
            aria-live="polite"
            data-results
        >
            <li
                v-for="entry in shown"
                :key="entry.line.key"
                class="flex flex-wrap items-center gap-x-3 gap-y-2 py-2.5 text-sm"
                :data-outcome="entry.line.result.outcome"
            >
                <UIcon :name="entry.look.icon" class="size-4 shrink-0" :class="entry.look.color" />
                <p class="min-w-0 flex-1 break-words">
                    <span class="font-medium text-highlighted">{{ entry.title }}</span>
                    <span class="text-toned">: {{ entry.text }}</span>
                </p>
                <UButton
                    v-if="entry.line.result.outcome === 'late'"
                    size="sm"
                    color="neutral"
                    variant="outline"
                    :label="t('contested.acceptLate')"
                    :disabled="busy"
                    data-accept-late
                    @click="accept(entry.line)"
                />
                <UButton
                    icon="i-lucide-x"
                    size="xs"
                    color="neutral"
                    variant="ghost"
                    :aria-label="t('contested.dismiss')"
                    :title="t('contested.dismiss')"
                    @click="dismiss(entry.line)"
                />
            </li>
        </ul>
    </section>
</template>
