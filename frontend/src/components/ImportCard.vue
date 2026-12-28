<script setup lang="ts">
/**
 * The form's newest AI import while it runs and until it's closed: reading the exam (pass 1),
 * then the rubric drafts (pass 2) with their progress, the AI's notes on the whole exam,
 * "Redo failed drafts" and "Remove imported exercises". Asks for the import every second
 * until both passes have ended; `changed` tells the step to reload its exercises (they appear
 * after pass 1, and each draft changes their badges).
 */
import { useToast } from "@nuxt/ui/composables";
import { useLocalStorage } from "@vueuse/core";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { ExerciseSummary } from "@/api/exams";
import {
    fetchImport,
    fetchImports,
    redoDrafts,
    removeImport,
    type ExamImport,
    type ImportNote,
} from "@/api/imports";
import { cancelJob, FINISHED, type Job } from "@/api/jobs";
import MarkdownView from "@/components/MarkdownView.vue";
import { useConfirm } from "@/composables/useConfirm";
import { POLL_MS } from "@/composables/useJob";
import { JOB_LOOK, jobPercent, useJobState, type JobLook } from "@/composables/useJobState";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    formId: number;
    /** The form's exercises, for the drafts that failed. */
    exercises: ExerciseSummary[];
    changeable: boolean;
}>();
const emit = defineEmits<{ changed: [] }>();

const { t } = useI18n();
const toast = useToast();
const confirm = useConfirm();
const jobState = useJobState();

/** Imports whose card was closed, so it stays closed after a reload. */
const closed = useLocalStorage<number[]>("trace-imports-closed", []);

const current = ref<ExamImport>();
let timer: ReturnType<typeof setTimeout> | undefined;
let stopped = false;

function ended(job: Job | null): boolean {
    return job !== null && FINISHED.includes(job.status);
}

/** Both passes are over: nothing changes by itself any more. */
const finished = computed<boolean>(() => {
    const record: ExamImport | undefined = current.value;
    if (!record || !ended(record.job)) {
        return false;
    }
    return record.job?.status !== "done" || record.draft_job === null || ended(record.draft_job);
});

/** The pass now at work (or the last one). */
const active = computed<Job | null>(() => current.value?.draft_job ?? current.value?.job ?? null);
const busy = computed<boolean>(() =>
    ["running", "pausing", "cancelling"].includes(active.value?.status ?? ""),
);

/** What changes the exercise list: pass 1 ending, and each draft. */
function stamp(record: ExamImport | undefined): string {
    return record
        ? `${record.job?.status ?? ""}|${record.draft_job?.status ?? ""}|${String(record.draft_job?.done ?? 0)}`
        : "";
}

function show(record: ExamImport | undefined): void {
    const before: string = stamp(current.value);
    const same: boolean = current.value?.id === record?.id;
    current.value = record;
    if (same && before !== stamp(record)) {
        emit("changed");
    }
    clearTimeout(timer);
    if (record && !finished.value && !stopped) {
        timer = setTimeout(() => void poll(record.id), POLL_MS);
    }
}

async function poll(id: number): Promise<void> {
    try {
        show(await fetchImport(id));
    } catch {
        // Backend briefly unreachable (e.g. restarting): keep trying.
        timer = setTimeout(() => void poll(id), POLL_MS);
    }
}

async function load(): Promise<void> {
    clearTimeout(timer);
    current.value = undefined;
    try {
        const [newest] = await fetchImports(props.formId);
        show(newest);
    } catch {
        // No card is better than an error here; the exercises still show.
    }
}

watch(() => props.formId, load, { immediate: true });
onBeforeUnmount(() => {
    stopped = true;
    clearTimeout(timer);
});

/** A just started import, from the step's dialog. */
function follow(record: ExamImport): void {
    closed.value = closed.value.filter((id) => id !== record.id);
    current.value = undefined;
    show(record);
}
defineExpose({ follow });

const visible = computed<boolean>(
    () => current.value !== undefined && !closed.value.includes(current.value.id),
);

const failedDrafts = computed<number>(
    () =>
        props.exercises.filter((e) => e.import_id === current.value?.id && e.ai_draft === "failed")
            .length,
);

const look = computed<JobLook>(() => {
    const record: ExamImport | undefined = current.value;
    if (finished.value && record?.job?.status === "done") {
        return failedDrafts.value > 0 || record.exercise_ids.length === 0
            ? JOB_LOOK.failed
            : JOB_LOOK.done;
    }
    return JOB_LOOK[active.value?.status ?? "queued"];
});

const line = computed<string>(() => {
    const record: ExamImport | undefined = current.value;
    const job: Job | null = active.value;
    if (!record || !job) {
        return "";
    }
    if (job.status === "paused") {
        return jobState.line(job);
    }
    if (record.job?.status === "failed") {
        return t("imports.failed");
    }
    if (record.job?.status === "cancelled") {
        return t("imports.cancelled");
    }
    if (!ended(record.job)) {
        return t("imports.reading");
    }
    if (record.exercise_ids.length === 0) {
        return t("imports.nothing");
    }
    if (record.draft_job === null || !ended(record.draft_job)) {
        return record.draft_job?.total
            ? t("imports.drafting", { done: record.draft_job.done, total: record.draft_job.total })
            : t("imports.waitingDrafts");
    }
    const n: number = record.exercise_ids.length;
    return t("imports.done", { n }, n);
});

const percent = computed<number | null>(() =>
    finished.value ? null : jobPercent(active.value ?? undefined),
);

const files = computed<string>(() => {
    const record: ExamImport | undefined = current.value;
    if (!record) {
        return "";
    }
    const n: number = record.files.length;
    return [t("imports.files_n", { n }, n), record.model].filter(Boolean).join(" · ");
});

function noteText(note: ImportNote): string {
    if (note.code === "label_taken") {
        return t("imports.labelTaken", { label: note.label, now: note.now });
    }
    if (note.code === "figure_left_out") {
        return t("imports.figureLeftOut", { name: note.name, label: note.label });
    }
    return note.text; // the AI's own: shown as HTML
}

function fail(error: unknown): void {
    toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
}

async function cancel(): Promise<void> {
    const job: Job | null = active.value;
    if (!job) {
        return;
    }
    try {
        await cancelJob(job.id);
        if (current.value) {
            await poll(current.value.id);
        }
    } catch (error: unknown) {
        fail(error);
    }
}

async function redo(): Promise<void> {
    if (!current.value) {
        return;
    }
    try {
        follow(await redoDrafts(current.value.id));
        emit("changed");
        toast.add({ title: t("imports.redoStarted"), icon: "i-lucide-sparkles" });
    } catch (error: unknown) {
        fail(error);
    }
}

async function remove(): Promise<void> {
    const record: ExamImport | undefined = current.value;
    if (!record) {
        return;
    }
    const n: number = record.exercise_ids.length;
    if (n > 0) {
        const sure: boolean = await confirm({
            title: t("imports.removeTitle"),
            description: t("imports.removeText", { n }, n),
            confirmLabel: t("imports.removeConfirm"),
        });
        if (!sure) {
            return;
        }
    }
    try {
        await removeImport(record.id);
        clearTimeout(timer);
        current.value = undefined;
        emit("changed");
        toast.add({ title: t("imports.removed"), icon: "i-lucide-check" });
    } catch (error: unknown) {
        fail(error);
    }
}

function close(): void {
    if (current.value) {
        closed.value = [...closed.value.filter((id) => id !== current.value?.id), current.value.id];
    }
}
</script>

<template>
    <div
        v-if="visible && current"
        class="flex flex-col gap-3 rounded-xl border border-default bg-default p-4"
        data-import-card
        :aria-busy="look.spin ? 'true' : 'false'"
    >
        <div class="flex items-start gap-3">
            <UIcon
                :name="look.icon"
                class="mt-0.5 size-5 shrink-0"
                :class="[look.text, { 'animate-spin': look.spin }]"
            />
            <div class="flex min-w-0 flex-1 flex-wrap items-start justify-between gap-x-3 gap-y-2">
                <div class="flex min-w-48 flex-1 flex-col">
                    <p class="font-semibold text-highlighted">
                        {{ t("imports.cardTitle") }}
                        <span class="ms-1 text-xs font-normal text-muted">{{ files }}</span>
                    </p>
                    <p class="text-sm text-muted" role="status">{{ line }}</p>
                    <p v-if="finished && failedDrafts > 0" class="text-sm text-error">
                        {{ t("imports.draftsFailed", { n: failedDrafts }, failedDrafts) }}
                    </p>
                    <p v-if="current.job?.error" class="text-sm text-error">
                        {{ current.job.error }}
                    </p>
                </div>
                <div class="flex flex-wrap gap-2">
                    <UButton
                        v-if="finished && failedDrafts > 0"
                        :label="t('imports.redo')"
                        icon="i-lucide-rotate-cw"
                        size="sm"
                        :disabled="!changeable"
                        @click="redo"
                    />
                    <UButton
                        v-if="!finished"
                        :label="t('imports.cancel')"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        :disabled="active?.status === 'cancelling'"
                        @click="cancel"
                    />
                    <UButton
                        v-if="finished || current.exercise_ids.length > 0"
                        :label="
                            current.exercise_ids.length > 0
                                ? t('imports.remove')
                                : t('imports.removeEmpty')
                        "
                        icon="i-lucide-trash-2"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        :disabled="!changeable || busy"
                        data-remove-import
                        @click="remove"
                    />
                    <UButton
                        v-if="finished"
                        icon="i-lucide-x"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        :aria-label="t('imports.close')"
                        @click="close"
                    />
                </div>
            </div>
        </div>
        <UProgress v-if="!finished" :model-value="percent" :color="look.color" size="sm" />
        <div
            v-if="current.notes.length > 0"
            class="flex flex-col gap-1.5 border-t border-default pt-3"
        >
            <p class="text-xs font-medium text-muted uppercase">{{ t("imports.notesTitle") }}</p>
            <ul class="flex flex-col gap-1 text-sm text-toned">
                <li
                    v-for="(note, index) in current.notes"
                    :key="index"
                    class="flex items-start gap-2"
                >
                    <UIcon name="i-lucide-info" class="mt-0.5 size-4 shrink-0 text-dimmed" />
                    <MarkdownView
                        v-if="note.code === 'ai'"
                        :html="note.text_html"
                        class="min-w-0 flex-1"
                    />
                    <span v-else>{{ noteText(note) }}</span>
                </li>
            </ul>
        </div>
    </div>
</template>
