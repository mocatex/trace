<script setup lang="ts">
/**
 * One exercise: its task and sample solution as students will see them, "Edit" switches a
 * text to Markdown with a live preview. Label, title and points change in a dialog.
 * "Previous / Next" go through the exercises of the same form. The rubric follows in M2.4b.
 */
import type { BreadcrumbItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useEventListener } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";

import { fetchExam, type Exam, type ExamForm, type ExerciseSummary } from "@/api/exams";
import { editExercise, fetchExercise, inputOf, type Exercise } from "@/api/exercises";
import AppPage from "@/components/AppPage.vue";
import ExerciseModal from "@/components/ExerciseModal.vue";
import MarkdownEditor from "@/components/MarkdownEditor.vue";
import MarkdownView from "@/components/MarkdownView.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { rubricBadge } from "@/examState";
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

const archived = computed<boolean>(() => {
    const course = exam.value?.course;
    return Boolean(course?.school_class.archived_at ?? course?.module.archived_at);
});
/** Exercises change only in setup, and not while class or module is archived. */
const changeable = computed<boolean>(() => exam.value?.status === "setup" && !archived.value);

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
            current.max_points === 1 ? 1 : 2, // 0.5 points are "points", too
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
        { label: current.title, to: paths.exam(current.id) },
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

const sections = computed<{ field: TextField; title: string; html: string; empty: string }[]>(
    () => {
        const current: Exercise | undefined = exercise.value;
        if (!current) {
            return [];
        }
        return [
            {
                field: "task",
                title: t("exercises.task"),
                html: current.task_html,
                empty: t("exercises.noTask"),
            },
            {
                field: "sample_solution",
                title: t("exercises.sampleSolution"),
                html: current.sample_solution_html,
                empty: t("exercises.noSampleSolution"),
            },
        ];
    },
);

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
                </template>
                <template #actions>
                    <UButton
                        icon="i-lucide-pencil"
                        color="neutral"
                        variant="outline"
                        :label="t('exercises.editDetails')"
                        :disabled="!changeable"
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

            <UAlert
                v-if="!changeable"
                color="neutral"
                variant="subtle"
                icon="i-lucide-lock"
                :title="archived ? t('exams.archivedReadOnly') : t('exams.readOnly')"
            />

            <section v-for="section in sections" :key="section.field" class="flex flex-col gap-3">
                <div class="flex items-center justify-between gap-3">
                    <SectionTitle>{{ section.title }}</SectionTitle>
                    <UButton
                        v-if="editing !== section.field"
                        icon="i-lucide-pencil"
                        color="neutral"
                        variant="ghost"
                        :label="t('common.edit')"
                        :disabled="!changeable || editing !== undefined"
                        @click="startEditing(section.field)"
                    />
                </div>
                <div v-if="editing === section.field" class="flex flex-col gap-3">
                    <MarkdownEditor
                        v-model="draft"
                        :html="section.html"
                        :placeholder="t('exercises.markdownPlaceholder')"
                    />
                    <UAlert v-if="saveError" color="error" variant="subtle" :title="saveError" />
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
                <div v-else class="rounded-xl border border-default p-5">
                    <MarkdownView :html="section.html" :empty="section.empty" />
                </div>
            </section>
        </template>
    </AppPage>
</template>
