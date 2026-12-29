<script setup lang="ts">
/**
 * One exercise: its task and sample solution as students will see them, "Edit" switches a
 * text to Markdown with a live preview. Label, title and points change in a dialog.
 * "Previous / Next" go through the exercises of the same form.
 *
 * The rubric (RubricSection) sits beside the texts when the page is wide enough, so criteria
 * are written with the sample solution in view; while a text is edited, it gets the whole
 * width and the rubric moves below.
 *
 * Figures (FiguresCard) are pictures the texts show; a picture pasted into a text being
 * edited becomes one, placed at the cursor.
 */
import type { BreadcrumbItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useEventListener } from "@vueuse/core";
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";

import { fetchExam, type Exam, type ExamForm, type ExerciseSummary } from "@/api/exams";
import {
    editExercise,
    fetchExercise,
    inputOf,
    markExerciseChecked,
    type Exercise,
} from "@/api/exercises";
import { addFigure, type FigureAdded, type PictureOrigin } from "@/api/figures";
import AppPage from "@/components/AppPage.vue";
import ExerciseModal from "@/components/ExerciseModal.vue";
import ExerciseNotes from "@/components/ExerciseNotes.vue";
import FiguresCard from "@/components/FiguresCard.vue";
import InfoTip from "@/components/InfoTip.vue";
import MarkdownEditor from "@/components/MarkdownEditor.vue";
import MarkdownView from "@/components/MarkdownView.vue";
import PageHeader from "@/components/PageHeader.vue";
import ReadOnlyLine from "@/components/ReadOnlyLine.vue";
import RubricSection from "@/components/RubricSection.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { courseArchived, formContentChangeable, rubricBadge } from "@/examState";
import { renameReferences } from "@/figures";
import { pointsPlural } from "@/format";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { paths } from "@/router/paths";

const props = defineProps<{ id: number }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const overlay = useOverlay();
const confirm = useConfirm();

/** The exercise and its exam (for the way back, the variant and Previous / Next). */
const page = useResource(async () => {
    const exercise: Exercise = await fetchExercise(props.id);
    const exam: Exam = await fetchExam(exercise.exam_id);
    return { exercise, exam };
});

const exercise = computed<Exercise | undefined>(() => page.data.value?.exercise);
const exam = computed<Exam | undefined>(() => page.data.value?.exam);
const form = computed<ExamForm | undefined>(() =>
    exam.value?.forms.find((f) => f.id === exercise.value?.form_id),
);

const archived = computed<boolean>(() => (exam.value ? courseArchived(exam.value.course) : false));
/** Texts, points and the rubric change until grading starts (those of a late variant until its
 * first scan arrives), and not while the class or module is archived. */
const changeable = computed<boolean>(() =>
    exam.value && form.value ? formContentChangeable(exam.value, form.value) : false,
);

const heading = computed<string>(() =>
    t("exercises.heading", { label: exercise.value?.label ?? "" }),
);

const subtitle = computed<string>(() => {
    const current: Exercise | undefined = exercise.value;
    if (!current) {
        return "";
    }
    return [
        current.title,
        t(
            "exercises.points",
            { points: format.points(current.max_points) },
            pointsPlural(current.max_points),
        ),
        t("exercises.step", { step: format.points(current.point_step) }),
    ]
        .filter(Boolean)
        .join(" · ");
});

const trail = computed<BreadcrumbItem[]>(() => {
    const current: Exam | undefined = exam.value;
    if (!current) {
        return [];
    }
    const variant: string =
        current.forms.length > 1
            ? ` · ${t("exams.variant", { label: form.value?.label ?? "" })}`
            : "";
    return [
        { label: t("nav.exams"), to: "/exams", icon: KINDS.exam.icon },
        { label: current.title, to: paths.exam(current.id, "exercises") },
        { label: heading.value + variant },
    ];
});

/** The exercises before and after this one in the same form. */
const neighbours = computed<{ previous?: ExerciseSummary; next?: ExerciseSummary }>(() => {
    const all: ExerciseSummary[] = form.value?.exercises ?? [];
    const index: number = all.findIndex((e) => e.id === props.id);
    return index < 0 ? {} : { previous: all[index - 1], next: all[index + 1] };
});

// ---- Editing a text: one at a time ----

type TextField = "task" | "sample_solution";

const editing = ref<TextField>();
const draft = ref<string>("");
const saving = ref<boolean>(false);
const saveError = ref<string>();

const unsaved = computed<boolean>(
    () => editing.value !== undefined && draft.value !== exercise.value?.[editing.value],
);

function startEditing(field: TextField): void {
    if (exercise.value) {
        editing.value = field;
        draft.value = exercise.value[field];
        saveError.value = undefined;
    }
}

function stopEditing(): void {
    editing.value = undefined;
    saveError.value = undefined;
}

async function save(): Promise<void> {
    const current: Exercise | undefined = exercise.value;
    const field: TextField | undefined = editing.value;
    if (!current || !field) {
        return;
    }
    saving.value = true;
    saveError.value = undefined;
    try {
        await editExercise(current.id, { ...inputOf(current), [field]: draft.value });
        await page.reload();
        stopEditing();
        toast.add({ title: t("exercises.saved"), icon: "i-lucide-check" });
    } catch (caught: unknown) {
        saveError.value = errorMessage(caught);
    } finally {
        saving.value = false;
    }
}

/** True if there's nothing unsaved, or the teacher agrees to drop it. */
async function mayDiscard(): Promise<boolean> {
    return (
        !unsaved.value ||
        confirm({
            title: t("exercises.discardTitle"),
            description: t("exercises.discardText"),
            confirmLabel: t("exercises.discard"),
        })
    );
}

async function cancel(): Promise<void> {
    if (await mayDiscard()) {
        stopEditing();
    }
}

// Leaving the page (also to the previous or next exercise) or closing the window.
onBeforeRouteLeave(mayDiscard);
onBeforeRouteUpdate(mayDiscard);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
    if (unsaved.value) {
        event.preventDefault();
    }
});

/** How a text section looks: by its role, so task and sample solution are never mixed up. */
interface TextSection {
    field: TextField;
    title: string;
    caption: string;
    icon: string;
    /** The card: the task follows the page (light or dark), the answer key is tinted. */
    card: string;
    chip: string;
    html: string;
    empty: string;
    /** E.g. "Written by the AI: check it". */
    badge?: string;
}

const sections = computed<TextSection[]>(() => {
    const current: Exercise | undefined = exercise.value;
    if (!current) {
        return [];
    }
    const inReports: boolean = exam.value?.settings.show_sample_solution ?? false;
    return [
        {
            field: "task",
            title: t("exercises.task"),
            caption: t("exercises.taskCaption"),
            icon: "i-lucide-file-text",
            card: "border-default bg-default",
            chip: "bg-elevated text-toned",
            html: current.task_html,
            empty: t("exercises.noTask"),
        },
        {
            field: "sample_solution",
            title: t("exercises.sampleSolution"),
            caption: inReports
                ? t("exercises.sampleSolutionInReports")
                : t("exercises.sampleSolutionNotInReports"),
            icon: "i-lucide-circle-check",
            card: "border-primary/25 bg-primary/5",
            chip: "bg-primary/10 text-primary",
            html: current.sample_solution_html,
            empty: t("exercises.noSampleSolution"),
            badge: current.solution_by_ai ? t("exercises.solutionByAi") : undefined,
        },
    ];
});

/** The backend's answer to a rubric or figure change: badge, problems, figures and the texts
 * as HTML follow it. A text being edited stays as typed. */
function exerciseChanged(updated: Exercise): void {
    if (page.data.value) {
        page.data.value = { ...page.data.value, exercise: updated };
    }
}

// ---- An imported exercise ----

/** Opening it is the check "Imported: check" asks for. */
watch(
    () => exercise.value?.id,
    async () => {
        const current: Exercise | undefined = exercise.value;
        if (current?.needs_check && changeable.value) {
            try {
                exerciseChanged(await markExerciseChecked(current.id));
            } catch {
                // The mark stays; nothing else depends on it.
            }
        }
    },
);

/** While the AI drafts its rubric, asked for every few seconds, so the draft appears. */
const DRAFT_POLL_MS = 3000;
let draftTimer: ReturnType<typeof setTimeout> | undefined;
watch(
    () => [exercise.value?.id, exercise.value?.ai_draft] as const,
    ([id, state]) => {
        clearTimeout(draftTimer);
        if (id !== undefined && state === "waiting") {
            draftTimer = setTimeout(() => {
                void fetchExercise(id)
                    .then((updated) => {
                        if (updated.id === exercise.value?.id) {
                            exerciseChanged(updated);
                        }
                    })
                    .catch(() => {
                        // Backend briefly unreachable: the next change of state asks again.
                    });
            }, DRAFT_POLL_MS);
        }
    },
);
onBeforeUnmount(() => {
    clearTimeout(draftTimer);
});

// ---- Figures ----

/** The editor of the text being edited (a list: it's inside the v-for, one at most). */
const editors = useTemplateRef<InstanceType<typeof MarkdownEditor>[]>("editor");

/** Adds the picture as a figure; its name, or undefined if that failed (a toast says why). */
async function addPicture(file: File, origin: PictureOrigin): Promise<string | undefined> {
    const current: Exercise | undefined = exercise.value;
    if (!current) {
        return undefined;
    }
    try {
        const added: FigureAdded = await addFigure(current.id, file, origin);
        exerciseChanged(added.exercise);
        return added.figure.name;
    } catch (caught: unknown) {
        toast.add({
            title: t("figures.failed", { file: file.name }),
            description: errorMessage(caught),
            color: "error",
            icon: "i-lucide-circle-alert",
        });
        return undefined;
    }
}

function insertFigure(name: string): void {
    editors.value?.[0]?.insertFigure(name);
}

/** The backend renamed the figure in the saved texts; the text being edited follows, too. */
function figureRenamed(old: string, name: string): void {
    if (editing.value !== undefined) {
        draft.value = renameReferences(draft.value, old, name);
    }
}

/** Label, title and points; new points that break a confirmed rubric start a draft. */
async function editDetails(current: Exercise, of: Exam): Promise<void> {
    const dialog = overlay.create(ExerciseModal, { destroyOnClose: true });
    const saved: Exercise | undefined = await dialog.open({
        formId: current.form_id,
        pointStep: of.settings.point_step,
        exercise: current,
    }).result;
    if (saved) {
        await page.reload();
        toast.add({ title: t("exercises.saved"), icon: "i-lucide-check" });
    }
}
</script>

<template>
    <AppPage>
        <UAlert
            v-if="page.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(page.error.value)"
        />
        <template v-else-if="exercise && exam">
            <PageHeader kind="exercise" :title="heading" :subtitle="subtitle" :trail="trail">
                <template #badges>
                    <UBadge
                        :label="t(rubricBadge(exercise).key)"
                        :color="rubricBadge(exercise).color"
                        variant="subtle"
                        size="lg"
                    />
                    <UTooltip v-if="exercise.points_by_ai" :text="t('exercises.pointsByAiTip')">
                        <UBadge
                            :label="t('exercises.pointsByAi')"
                            icon="i-lucide-sparkles"
                            color="warning"
                            variant="subtle"
                            size="lg"
                            data-points-by-ai
                        />
                    </UTooltip>
                </template>
                <template #actions>
                    <UButton
                        v-if="changeable"
                        icon="i-lucide-pencil"
                        color="neutral"
                        variant="outline"
                        :label="t('exercises.editDetails')"
                        @click="editDetails(exercise, exam)"
                    />
                    <UFieldGroup>
                        <UButton
                            icon="i-lucide-chevron-left"
                            color="neutral"
                            variant="outline"
                            :label="t('exercises.previous')"
                            :to="
                                neighbours.previous
                                    ? paths.exercise(neighbours.previous.id)
                                    : undefined
                            "
                            :disabled="!neighbours.previous"
                        />
                        <UButton
                            trailing-icon="i-lucide-chevron-right"
                            color="neutral"
                            variant="outline"
                            :label="t('exercises.next')"
                            :to="neighbours.next ? paths.exercise(neighbours.next.id) : undefined"
                            :disabled="!neighbours.next"
                        />
                    </UFieldGroup>
                </template>
            </PageHeader>

            <ReadOnlyLine
                v-if="!changeable"
                :text="
                    archived
                        ? t('exams.archivedReadOnly')
                        : t(form?.released ? 'exams.releasedReadOnly' : 'exams.readOnly')
                "
            />

            <UAlert
                v-if="exercise.ai_draft === 'waiting'"
                color="primary"
                variant="subtle"
                icon="i-lucide-loader-circle"
                :ui="{ icon: 'animate-spin' }"
                :title="t('exercises.draftingHint')"
                data-drafting
            />
            <UAlert
                v-else-if="exercise.ai_draft === 'failed'"
                color="error"
                variant="subtle"
                icon="i-lucide-circle-x"
                :title="t('exercises.draftFailedHint')"
                data-draft-failed
            />
            <ExerciseNotes
                :exercise="exercise"
                :changeable="changeable"
                @changed="exerciseChanged"
            />

            <div class="@container">
                <div
                    class="grid items-start gap-x-10 gap-y-10"
                    :class="{ '@4xl:grid-cols-2': editing === undefined }"
                >
                    <div class="flex min-w-0 flex-col gap-4">
                        <section
                            v-for="section in sections"
                            :key="section.field"
                            class="rounded-xl border"
                            :class="section.card"
                        >
                            <header class="flex items-center gap-3 px-5 pt-4 pb-3">
                                <span
                                    class="grid size-8 shrink-0 place-items-center rounded-lg"
                                    :class="section.chip"
                                >
                                    <UIcon :name="section.icon" class="size-4" />
                                </span>
                                <div class="min-w-0 flex-1">
                                    <h2
                                        class="flex flex-wrap items-center gap-x-2 gap-y-1 font-semibold text-highlighted"
                                    >
                                        {{ section.title }}
                                        <InfoTip :text="section.caption" />
                                        <UBadge
                                            v-if="section.badge"
                                            :label="section.badge"
                                            icon="i-lucide-sparkles"
                                            color="warning"
                                            variant="subtle"
                                            size="sm"
                                            data-solution-by-ai
                                        />
                                    </h2>
                                </div>
                                <UButton
                                    v-if="changeable && editing !== section.field"
                                    icon="i-lucide-pencil"
                                    color="neutral"
                                    variant="ghost"
                                    :label="t('common.edit')"
                                    :disabled="editing !== undefined"
                                    @click="startEditing(section.field)"
                                />
                            </header>
                            <div
                                v-if="editing === section.field"
                                class="flex flex-col gap-3 px-5 pb-5"
                            >
                                <MarkdownEditor
                                    ref="editor"
                                    v-model="draft"
                                    :html="section.html"
                                    :placeholder="t('exercises.markdownPlaceholder')"
                                    :exercise-id="exercise.id"
                                    :figures="exercise.figures"
                                    :add-picture="addPicture"
                                />
                                <UAlert
                                    v-if="saveError"
                                    color="error"
                                    variant="subtle"
                                    :title="saveError"
                                />
                                <div class="flex justify-end gap-2">
                                    <UButton
                                        color="neutral"
                                        variant="ghost"
                                        :label="t('common.cancel')"
                                        @click="cancel"
                                    />
                                    <UButton
                                        :label="t('common.save')"
                                        :loading="saving"
                                        :disabled="!unsaved"
                                        @click="save"
                                    />
                                </div>
                            </div>
                            <div v-else class="px-5 pb-5">
                                <MarkdownView :html="section.html" :empty="section.empty" />
                            </div>
                        </section>
                        <FiguresCard
                            :exercise="exercise"
                            :changeable="changeable"
                            :can-insert="editing !== undefined"
                            :add-picture="addPicture"
                            @changed="exerciseChanged"
                            @renamed="figureRenamed"
                            @insert="insertFigure"
                        />
                    </div>
                    <div class="flex min-w-0 flex-col gap-4">
                        <RubricSection
                            :exercise="exercise"
                            :changeable="changeable"
                            @changed="exerciseChanged"
                        />
                    </div>
                </div>
            </div>
        </template>
    </AppPage>
</template>
