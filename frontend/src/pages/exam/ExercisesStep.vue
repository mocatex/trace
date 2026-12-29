<script setup lang="ts">
import type { DropdownMenuItem, TableColumn, TabsItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";

import {
    addVariant,
    deleteForms,
    type Exam,
    type ExamForm,
    type ExerciseSummary,
} from "@/api/exams";
import {
    deleteExercises,
    reorderExercises,
    requestMissingAiDrafts,
    type Exercise,
} from "@/api/exercises";
import type { ExamImport } from "@/api/imports";
import EmptyState from "@/components/EmptyState.vue";
import ExerciseModal from "@/components/ExerciseModal.vue";
import ImportBadges from "@/components/ImportBadges.vue";
import ImportCard from "@/components/ImportCard.vue";
import ImportModal from "@/components/ImportModal.vue";
import InfoTip from "@/components/InfoTip.vue";
import LinkCard from "@/components/LinkCard.vue";
import ReadOnlyLine from "@/components/ReadOnlyLine.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import StatusCard, { type Tone } from "@/components/StatusCard.vue";
import { useFormat } from "@/composables/useFormat";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import {
    formContentChangeable,
    courseArchived,
    formStructureChangeable,
    preparationIssues,
    readinessIssues,
    rubricBadge,
    structureChangeable,
    type Issue,
} from "@/examState";
import { errorMessage } from "@/i18n";
import { moved } from "@/lists";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";

/**
 * The Exercises step: the exam's course, whether it's ready for the scans and for grading,
 * and its exercises, one tab per variant. Each exercise has its own page.
 */
const { t } = useI18n();
const router = useRouter();
const format = useFormat();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();
const exam = useExamOfPage();

/** Forms waiting to be removed (Undo still possible) are hidden. */
const forms = computed<ExamForm[]>(() => undo.withoutPending("form", exam.data.value?.forms ?? []));

/** The variant shown; the first one (or the one a link names) until another tab is chosen. */
const chosenId = ref<number | undefined>(Number(useRoute().query.variant) || undefined);
const shown = computed<ExamForm | undefined>(
    () => forms.value.find((f) => f.id === chosenId.value) ?? forms.value[0],
);
const tabValue = computed<string | undefined>({
    get: () => (shown.value ? String(shown.value.id) : undefined),
    set: (value) => {
        chosenId.value = Number(value);
    },
});

const archived = computed<boolean>(() =>
    exam.data.value ? courseArchived(exam.data.value.course) : false,
);
/** Exercises and variants are added, removed and reordered only in setup (a variant prepared for
 * a late exam: until its first scan arrives), and not while the class or module is archived;
 * their texts, points and rubrics change until grading. */
const changeable = computed<boolean>(() =>
    exam.data.value && shown.value ? formStructureChangeable(exam.data.value, shown.value) : false,
);
const canAddVariant = computed<boolean>(() =>
    exam.data.value ? structureChangeable(exam.data.value) : false,
);
const contentOpen = computed<boolean>(() =>
    exam.data.value && shown.value ? formContentChangeable(exam.data.value, shown.value) : false,
);
const readOnlyText = computed<string>(() => {
    if (archived.value) {
        return t("exams.archivedReadOnly");
    }
    return t(shown.value?.released ? "exams.releasedReadOnly" : "exams.readOnly");
});
const issues = computed<Issue[]>(() => (exam.data.value ? readinessIssues(exam.data.value) : []));
const scanIssues = computed<Issue[]>(() => issues.value.filter((i) => i.before === "scans"));
const gradingIssues = computed<Issue[]>(() => issues.value.filter((i) => i.before === "grading"));

function listed(some: Issue[]): string {
    return some.map((issue) => t(issue.key, issue.n)).join(" · ");
}

interface Status {
    tone: Tone;
    icon: string;
    title: string;
    text: string;
    textWarns?: boolean;
    to?: string;
}

/** Where an exam that can still change stands, most important first: what the scans still need, or
 * (with a link to the Scans step) ready, or the scans have started; plus what grading needs
 * (in amber once the scans have started, when it's the next thing to do). */
const status = computed<Status>(() => {
    const current: Exam | undefined = exam.data.value;
    const scans: string | undefined = current ? paths.exam(current.id, "scans") : undefined;
    const beforeGrading: string = t("exams.beforeGrading", { issues: listed(gradingIssues.value) });
    const gradingOpen: boolean = gradingIssues.value.length > 0;
    if (current && shown.value?.in_preparation && changeable.value) {
        const needed: Issue[] = preparationIssues(current, shown.value);
        return {
            tone: needed.length > 0 ? "warning" : "success",
            icon: "i-lucide-calendar-clock",
            title: t("lateExams.variantOpen", { label: shown.value.label ?? "" }),
            text:
                needed.length > 0
                    ? t("exams.beforeGrading", { issues: listed(needed) })
                    : t("lateExams.variantReady"),
        };
    }
    if (current?.status === "ingest") {
        return {
            tone: "neutral",
            icon: "i-lucide-lock",
            title: t("exams.structureLocked"),
            text: gradingOpen ? beforeGrading : t("exams.status.locked"),
            textWarns: gradingOpen,
            to: scans,
        };
    }
    if (scanIssues.value.length > 0) {
        return {
            tone: "warning",
            icon: "i-lucide-circle-alert",
            title: t("exams.notReady"),
            text: listed(scanIssues.value),
        };
    }
    return {
        tone: "success",
        icon: "i-lucide-circle-check",
        title: t("exams.ready"),
        text: gradingOpen ? beforeGrading : t("exams.readyHint"),
        to: scans,
    };
});

const tabs = computed<TabsItem[]>(() =>
    forms.value.map((form) => ({
        label: t("exams.variant", { label: form.label ?? "" }),
        value: String(form.id),
        badge: { label: format.points(form.total), color: "neutral", variant: "soft" },
    })),
);

/** A new order, shown right away while it's being saved. */
const order = ref<number[]>();

/** The shown form's exercises; those waiting to be deleted are hidden. */
const exercises = computed<ExerciseSummary[]>(() => {
    const rows: ExerciseSummary[] = undo.withoutPending("exercise", shown.value?.exercises ?? []);
    const ids: number[] | undefined = order.value;
    return ids ? rows.toSorted((a, b) => ids.indexOf(a.id) - ids.indexOf(b.id)) : rows;
});
const selection = useSelection(() => exercises.value.map((e) => e.id));
watch(shown, () => {
    selection.clear();
});

const columns = computed<TableColumn<ExerciseSummary>[]>(() => [
    { accessorKey: "label", header: t("exams.label") },
    // Takes the free width; a long start of the task is cut off instead of widening the table.
    { id: "title", header: t("exercises.titleColumn"), meta: { class: { td: "w-full max-w-0" } } },
    { id: "points", header: t("exams.points"), meta: { class: { td: "text-end" } } },
    { id: "rubric", header: t("exams.rubricColumn") },
]);

function openExercise(exercise: ExerciseSummary): void {
    void router.push(paths.exercise(exercise.id));
}

/** Saves the new order of the shown form; labels stay as printed. */
async function saveOrder(ids: number[]): Promise<void> {
    if (!shown.value) {
        return;
    }
    order.value = ids;
    try {
        await reorderExercises(shown.value.id, ids);
        await exam.reload();
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        order.value = undefined;
    }
}

/** One place up (-1) or down (+1). */
async function move(exercise: ExerciseSummary, by: -1 | 1): Promise<void> {
    const ids: number[] = exercises.value.map((e) => e.id);
    const from: number = ids.indexOf(exercise.id);
    const to: number = from + by;
    if (from >= 0 && to >= 0 && to < ids.length) {
        await saveOrder(moved(ids, from, to));
    }
}

/** A new exercise at the end; its page opens to write the task. */
async function newExercise(current: Exam, form: ExamForm): Promise<void> {
    const dialog = overlay.create(ExerciseModal, { destroyOnClose: true });
    const created: Exercise | undefined = await dialog.open({
        formId: form.id,
        pointStep: current.settings.point_step,
    }).result;
    if (created) {
        await router.push(paths.exercise(created.id));
    }
}

const importCard = useTemplateRef<InstanceType<typeof ImportCard>>("importCard");

/** The AI import into the shown variant; its card then follows it. */
async function importExercises(form: ExamForm): Promise<void> {
    const dialog = overlay.create(ImportModal, { destroyOnClose: true });
    const started: ExamImport | undefined = await dialog.open({
        formId: form.id,
        variantLabel: forms.value.length > 1 ? (form.label ?? "") : null,
    }).result;
    if (started) {
        importCard.value?.follow(started);
    }
}

/** Some exercise of the variant has an empty rubric the AI isn't drafting yet. */
function missingRubrics(form: ExamForm): boolean {
    return form.exercises.some((e) => e.rubric_empty && e.ai_draft !== "waiting");
}

/** The AI drafts every exercise of the variant whose rubric is still empty. */
const drafting = ref<boolean>(false);
async function draftMissing(form: ExamForm): Promise<void> {
    drafting.value = true;
    try {
        const count: number = await requestMissingAiDrafts(form.id);
        toast.add({
            title: t("exercises.draftsStarted", { count }, count),
            icon: "i-lucide-sparkles",
        });
        await exam.reload();
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-x" });
    } finally {
        drafting.value = false;
    }
}

/** While the AI drafts any exercise, the list is asked for again every few seconds. */
const DRAFT_POLL_MS = 3000;
let draftTimer: ReturnType<typeof setTimeout> | undefined;
const anyDrafting = computed<boolean>(() =>
    forms.value.some((form) => form.exercises.some((e) => e.ai_draft === "waiting")),
);
watch(
    () => [anyDrafting.value, exam.data.value] as const,
    ([waiting]) => {
        clearTimeout(draftTimer);
        if (waiting) {
            draftTimer = setTimeout(() => void exam.reload(), DRAFT_POLL_MS);
        }
    },
    { immediate: true },
);
onBeforeUnmount(() => {
    clearTimeout(draftTimer);
});

async function removeExercises(rows: ExerciseSummary[]): Promise<void> {
    const [first] = rows;
    if (!first || !changeable.value) {
        return;
    }
    const n: number = rows.length;
    await undo.deleteLater({
        kind: "exercise",
        ids: rows.map((e) => e.id),
        confirm: {
            title: t("exercises.deleteConfirmTitle", { label: first.label, n }, n),
            description: t("exercises.deleteConfirmText", n),
            confirmLabel: t("common.deleteN", { n }, n),
        },
        done: t("exercises.deleted", { label: first.label, n }, n),
        run: deleteExercises,
        after: exam.reload,
    });
    selection.clear();
}

function actions(selected: ExerciseSummary[]): DropdownMenuItem[][] {
    const [first] = selected;
    const current: Exam | undefined = exam.data.value;
    const form: ExamForm | undefined = shown.value;
    if (!first) {
        return changeable.value && current && form
            ? [
                  [
                      {
                          label: t("exercises.new"),
                          icon: "i-lucide-plus",
                          onSelect: () => void newExercise(current, form),
                      },
                  ],
              ]
            : [];
    }
    const one: boolean = selected.length === 1;
    const index: number = exercises.value.findIndex((e) => e.id === first.id);
    return [
        [
            {
                label: t("common.open"),
                icon: "i-lucide-folder-open",
                disabled: !one,
                onSelect: () => {
                    openExercise(first);
                },
            },
        ],
        [
            {
                label: t("exercises.moveUp"),
                icon: "i-lucide-arrow-up",
                disabled: !one || !changeable.value || index <= 0,
                onSelect: () => void move(first, -1),
            },
            {
                label: t("exercises.moveDown"),
                icon: "i-lucide-arrow-down",
                disabled: !one || !changeable.value || index >= exercises.value.length - 1,
                onSelect: () => void move(first, 1),
            },
        ],
        [
            {
                label: one ? t("common.delete") : t("common.deleteN", { n: selected.length }),
                icon: "i-lucide-trash-2",
                color: "error",
                disabled: !changeable.value,
                onSelect: () => void removeExercises(selected),
            },
        ],
    ];
}

async function addVariantOfShown(current: Exam, from: ExamForm): Promise<void> {
    try {
        const updated: Exam = await addVariant(current.id, from.id);
        const added: ExamForm | undefined = updated.forms.at(-1);
        const source: string = updated.forms.find((f) => f.id === from.id)?.label ?? "";
        await exam.reload();
        chosenId.value = added?.id;
        toast.add({
            title: t("exams.variantAdded", { label: added?.label ?? "", from: source }),
            icon: "i-lucide-check",
        });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    }
}

async function removeVariant(form: ExamForm): Promise<void> {
    const label: string = form.label ?? "";
    await undo.deleteLater({
        kind: "form",
        ids: [form.id],
        confirm: {
            title: t("exams.removeConfirmTitle", { label }),
            description: t("exams.removeConfirmText"),
            confirmLabel: t("exams.removeConfirmButton"),
        },
        done: t("exams.removed", { label }),
        run: deleteForms,
        after: exam.reload,
    });
}
</script>

<template>
    <div v-if="exam.data.value" class="flex flex-col gap-6">
        <!-- Where the exam stands, and where it was copied from (the course is in the header). -->
        <div
            :class="[
                'grid gap-3',
                exam.data.value.copied_from ? 'md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]' : '',
            ]"
        >
            <ReadOnlyLine v-if="!contentOpen && !changeable" :text="readOnlyText" />
            <StatusCard v-else v-bind="status" />
            <LinkCard
                v-if="exam.data.value.copied_from"
                kind="exam"
                :to="paths.exam(exam.data.value.copied_from.id)"
                :prefix="t('exams.copiedFrom')"
                :title="exam.data.value.copied_from.title"
                :subtitle="exam.data.value.copied_from.exam_code"
            />
        </div>

        <section class="flex flex-col gap-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
                <div class="flex items-center gap-2">
                    <SectionTitle :count="exercises.length">
                        {{ t("exams.exercises") }}
                    </SectionTitle>
                    <span v-if="shown" class="text-muted" data-total-points>
                        · {{ t("exams.totalPoints", { points: format.points(shown.total) }) }}
                    </span>
                </div>
                <div v-if="changeable" class="flex flex-wrap items-center gap-2">
                    <InfoTip
                        v-if="canAddVariant"
                        :text="t('exams.addVariantHelp')"
                        data-variant-info
                    />
                    <UButton
                        v-if="canAddVariant"
                        icon="i-lucide-copy-plus"
                        color="neutral"
                        variant="outline"
                        :label="t('exams.addVariant')"
                        :disabled="!shown"
                        @click="shown && addVariantOfShown(exam.data.value, shown)"
                    />
                    <UButton
                        icon="i-lucide-sparkles"
                        color="neutral"
                        variant="outline"
                        :label="t('imports.button')"
                        :disabled="!shown"
                        data-import-button
                        @click="shown && importExercises(shown)"
                    />
                    <UButton
                        v-if="changeable && shown && missingRubrics(shown)"
                        icon="i-lucide-scale"
                        color="neutral"
                        variant="outline"
                        :label="t('exercises.draftMissing')"
                        :loading="drafting"
                        data-draft-missing
                        @click="shown && draftMissing(shown)"
                    />
                    <UButton
                        icon="i-lucide-plus"
                        :label="t('exercises.new')"
                        :disabled="!shown"
                        @click="shown && newExercise(exam.data.value, shown)"
                    />
                </div>
            </div>
            <UTabs
                v-if="forms.length > 1"
                v-model="tabValue"
                :items="tabs"
                :content="false"
                variant="link"
            />
            <div
                v-if="shown && forms.length > 1"
                class="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted"
            >
                <span>
                    {{ t("exams.variantCode") }}:
                    <span class="font-mono text-highlighted">{{ shown.marker_code }}</span>
                </span>
                <UButton
                    v-if="changeable"
                    icon="i-lucide-trash-2"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    class="ms-auto"
                    :label="t('exams.removeVariant')"
                    @click="removeVariant(shown)"
                />
            </div>
            <ImportCard
                v-if="shown"
                ref="importCard"
                :form-id="shown.id"
                :exercises="exercises"
                :changeable="changeable"
                @changed="exam.reload"
            />
            <SelectableTable
                v-if="exercises.length > 0"
                :rows="exercises"
                :columns="columns"
                :selection="selection"
                :actions="actions"
                :sortable="changeable && exercises.length > 1"
                @open="openExercise"
                @delete="removeExercises"
                @reorder="saveOrder"
            >
                <template #label-cell="{ row }">
                    <span class="font-medium whitespace-nowrap text-highlighted">
                        {{ row.original.label }}
                    </span>
                </template>
                <template #title-cell="{ row }">
                    <span v-if="row.original.title" class="block truncate text-highlighted">
                        {{ row.original.title }}
                    </span>
                    <span
                        v-else-if="row.original.task_start"
                        class="block truncate text-muted"
                        :title="row.original.task_start"
                    >
                        {{ row.original.task_start }}
                    </span>
                    <span v-else class="text-dimmed italic">{{ t("exercises.noTask") }}</span>
                </template>
                <template #points-cell="{ row }">
                    <span class="whitespace-nowrap tabular-nums">
                        {{ format.points(row.original.max_points) }}
                    </span>
                    <span
                        v-if="row.original.points_by_ai"
                        class="block text-xs whitespace-nowrap text-warning"
                        data-points-proposed
                    >
                        {{ t("exercises.pointsProposed") }}
                    </span>
                </template>
                <template #rubric-cell="{ row }">
                    <div class="flex items-center gap-1.5 whitespace-nowrap">
                        <UBadge
                            :label="t(rubricBadge(row.original).key)"
                            :color="rubricBadge(row.original).color"
                            variant="subtle"
                        />
                        <ImportBadges :exercise="row.original" />
                    </div>
                </template>
            </SelectableTable>
            <EmptyState v-else icon="i-lucide-list-plus" :text="t('exams.noExercises')" />
        </section>
    </div>
</template>
