<script setup lang="ts">
import type { DropdownMenuItem, TableColumn, TabsItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import {
    addVariant,
    deleteForms,
    fetchExam,
    type Exam,
    type ExamForm,
    type ExerciseSummary,
} from "@/api/exams";
import { deleteExercises, reorderExercises, type Exercise } from "@/api/exercises";
import { prefetchMarkScale } from "@/api/marks";
import AppPage from "@/components/AppPage.vue";
import EmptyState from "@/components/EmptyState.vue";
import ExamSettingsPanel from "@/components/ExamSettingsPanel.vue";
import ExerciseModal from "@/components/ExerciseModal.vue";
import LinkCard from "@/components/LinkCard.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useExamActions } from "@/composables/useExamActions";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import {
    examTotal,
    finestPointStep,
    readinessIssues,
    rubricBadge,
    STATUS_COLOR,
    type Issue,
} from "@/examState";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { moved } from "@/lists";
import { paths } from "@/router/paths";

/**
 * One exam: what it is, whether it's ready for the scans, and its exercises, one tab per
 * variant. Its settings open in a side panel; each exercise has its own page.
 */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const router = useRouter();
const format = useFormat();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();
const exam = useResource(() => fetchExam(props.id));
const { openCopyModal } = useExamActions(exam.reload);

// Fetches the mark table ahead, so it's there the moment the settings open.
watch(exam.data, (current) => {
    if (current) {
        prefetchMarkScale({
            pointsForTopMark: current.grade_scale.points_for_top_mark ?? examTotal(current),
            pointStep: finestPointStep(current, current.settings.point_step),
        });
    }
});

/** Forms waiting to be removed (Undo still possible) are hidden. */
const forms = computed<ExamForm[]>(() => undo.withoutPending("form", exam.data.value?.forms ?? []));

/** The variant shown; the first one until another tab is chosen. */
const chosenId = ref<number>();
const shown = computed<ExamForm | undefined>(
    () => forms.value.find((f) => f.id === chosenId.value) ?? forms.value[0],
);
const tabValue = computed<string | undefined>({
    get: () => (shown.value ? String(shown.value.id) : undefined),
    set: (value) => {
        chosenId.value = Number(value);
    },
});

const archived = computed<boolean>(() => {
    const course = exam.data.value?.course;
    return Boolean(course?.school_class.archived_at ?? course?.module.archived_at);
});
/** Exercises and variants change only in setup, and not while class or module is archived. */
const changeable = computed<boolean>(() => exam.data.value?.status === "setup" && !archived.value);
const issues = computed<Issue[]>(() => (exam.data.value ? readinessIssues(exam.data.value) : []));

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

/** The settings panel; after "Save" the page shows the new values (code, date, …). */
async function openSettings(current: Exam): Promise<void> {
    const panel = overlay.create(ExamSettingsPanel, { destroyOnClose: true });
    const saved: Exam | undefined = await panel.open({ exam: current, readOnly: !changeable.value })
        .result;
    if (saved) {
        await exam.reload();
        toast.add({ title: t("examSettings.saved"), icon: "i-lucide-check" });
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
    <AppPage>
        <UAlert
            v-if="exam.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(exam.error.value)"
        />
        <template v-else-if="exam.data.value">
            <PageHeader
                kind="exam"
                :title="exam.data.value.title"
                :subtitle="`${format.date(exam.data.value.exam_date)} · ${t(`exams.languages.${exam.data.value.language}`)}`"
                :trail="[
                    { label: t('nav.exams'), to: '/exams', icon: KINDS.exam.icon },
                    { label: exam.data.value.title },
                ]"
            >
                <template #badges>
                    <UBadge
                        :label="t(`exams.states.${exam.data.value.status}`)"
                        :color="STATUS_COLOR[exam.data.value.status]"
                        variant="subtle"
                        size="lg"
                    />
                    <UBadge
                        :label="exam.data.value.exam_code"
                        color="neutral"
                        variant="outline"
                        size="lg"
                        class="font-mono"
                    />
                </template>
                <template #actions>
                    <UButton
                        icon="i-lucide-copy"
                        color="neutral"
                        variant="outline"
                        :label="t('exams.copy')"
                        @click="openCopyModal(exam.data.value)"
                    />
                    <UButton
                        icon="i-lucide-settings-2"
                        color="neutral"
                        variant="outline"
                        :label="t('examSettings.open')"
                        @click="openSettings(exam.data.value)"
                    />
                </template>
            </PageHeader>

            <div class="grid gap-3 sm:grid-cols-2">
                <LinkCard
                    kind="course"
                    :to="paths.course(exam.data.value.course.id)"
                    :prefix="t('exams.course')"
                    :title="`${exam.data.value.course.module.code} · ${exam.data.value.course.school_class.name}`"
                    :subtitle="exam.data.value.course.module.name"
                    :badge="exam.data.value.course.term"
                    :note="archived ? t('common.archivedBadge') : null"
                />
                <LinkCard
                    v-if="exam.data.value.copied_from"
                    kind="exam"
                    :to="paths.exam(exam.data.value.copied_from.id)"
                    :prefix="t('exams.copiedFrom')"
                    :title="exam.data.value.copied_from.title"
                    :badge="exam.data.value.copied_from.exam_code"
                />
            </div>

            <UAlert
                v-if="archived"
                color="warning"
                variant="subtle"
                icon="i-lucide-archive"
                :title="t('exams.archivedReadOnly')"
            />
            <UAlert
                v-else-if="exam.data.value.status !== 'setup'"
                color="neutral"
                variant="subtle"
                icon="i-lucide-lock"
                :title="t('exams.readOnly')"
            />
            <UAlert
                v-else-if="issues.length > 0"
                color="warning"
                variant="subtle"
                icon="i-lucide-circle-alert"
                :title="t('exams.notReady')"
                :description="issues.map((issue) => t(issue.key, issue.n)).join(' · ')"
            />
            <UAlert
                v-else
                color="success"
                variant="subtle"
                icon="i-lucide-circle-check"
                :title="t('exams.ready')"
                :description="t('exams.readyHint')"
            />

            <section class="flex flex-col gap-3">
                <div class="flex flex-wrap items-center justify-between gap-3">
                    <SectionTitle :count="exam.data.value.exercise_count">
                        {{ t("exams.exercises") }}
                    </SectionTitle>
                    <div class="flex flex-wrap gap-2">
                        <UTooltip :text="t('exams.addVariantHelp')">
                            <UButton
                                icon="i-lucide-copy-plus"
                                color="neutral"
                                variant="outline"
                                :label="t('exams.addVariant')"
                                :disabled="!changeable || !shown"
                                @click="shown && addVariantOfShown(exam.data.value, shown)"
                            />
                        </UTooltip>
                        <UButton
                            icon="i-lucide-plus"
                            :label="t('exercises.new')"
                            :disabled="!changeable || !shown"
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
                    v-if="shown"
                    class="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm text-muted"
                >
                    <span v-if="forms.length > 1">
                        {{ t("exams.variantCode") }}:
                        <span class="font-mono text-highlighted">{{ shown.marker_code }}</span>
                    </span>
                    <span>
                        {{ t("exams.totalPoints", { points: format.points(shown.total) }) }}
                    </span>
                    <UButton
                        v-if="forms.length > 1"
                        icon="i-lucide-trash-2"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        class="ms-auto"
                        :label="t('exams.removeVariant')"
                        :disabled="!changeable"
                        @click="removeVariant(shown)"
                    />
                </div>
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
                    </template>
                    <template #rubric-cell="{ row }">
                        <UBadge
                            :label="t(rubricBadge(row.original).key)"
                            :color="rubricBadge(row.original).color"
                            variant="subtle"
                        />
                    </template>
                </SelectableTable>
                <EmptyState v-else icon="i-lucide-list-plus" :text="t('exams.noExercises')" />
            </section>
        </template>
    </AppPage>
</template>
