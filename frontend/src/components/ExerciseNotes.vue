<script setup lang="ts">
/**
 * The AI's open notes on an imported exercise, above its texts: what it is about, what the
 * AI noticed, and where it suggests a fix "Show fix" (side by side with what is there now)
 * and "Apply". Apply and Dismiss can be undone from their toast.
 */
import { useOverlay } from "@nuxt/ui/composables";
import { useI18n } from "vue-i18n";

import {
    applyNote,
    dismissNote,
    fetchExercise,
    reopenNote,
    type Exercise,
    type ExerciseNote,
} from "@/api/exercises";
import InfoTip from "@/components/InfoTip.vue";
import MarkdownView from "@/components/MarkdownView.vue";
import NoteFixModal from "@/components/NoteFixModal.vue";
import { useUndo } from "@/composables/useUndo";

const props = defineProps<{ exercise: Exercise; changeable: boolean }>();
const emit = defineEmits<{ changed: [exercise: Exercise] }>();
const { t } = useI18n();
const overlay = useOverlay();
const undo = useUndo();

const ABOUT: Record<ExerciseNote["about"], { key: string; icon: string }> = {
    task: { key: "exercises.aboutTask", icon: "i-lucide-file-text" },
    solution: { key: "exercises.aboutSolution", icon: "i-lucide-circle-check" },
    rubric: { key: "exercises.aboutRubric", icon: "i-lucide-list-checks" },
};

function hasFix(note: ExerciseNote): boolean {
    return (
        note.suggested_solution !== null ||
        note.suggested_rubric !== null ||
        note.suggested_task !== null
    );
}

async function reload(): Promise<void> {
    emit("changed", await fetchExercise(props.exercise.id));
}

async function apply(note: ExerciseNote): Promise<void> {
    await undo.changeNow({
        done: t("exercises.applied"),
        run: async () => {
            await applyNote(note.id);
        },
        undo: async () => {
            await reopenNote(note.id);
        },
        after: reload,
    });
}

async function dismiss(note: ExerciseNote): Promise<void> {
    await undo.changeNow({
        done: t("exercises.dismissed"),
        run: async () => {
            await dismissNote(note.id);
        },
        undo: async () => {
            await reopenNote(note.id);
        },
        after: reload,
    });
}

async function showFix(note: ExerciseNote): Promise<void> {
    const dialog = overlay.create(NoteFixModal, { destroyOnClose: true });
    const chosen: boolean | undefined = await dialog.open({
        exercise: props.exercise,
        note,
        changeable: props.changeable,
    }).result;
    if (chosen === true) {
        await apply(note);
    }
}
</script>

<template>
    <section
        v-if="exercise.open_notes.length > 0"
        class="flex flex-col gap-3 rounded-xl border border-warning/30 bg-warning/5 px-5 py-4"
        data-exercise-notes
    >
        <h2 class="flex items-center gap-2 font-semibold text-highlighted">
            <UIcon name="i-lucide-message-square-warning" class="size-4 text-warning" />
            {{ t("exercises.notesTitle") }}
            <InfoTip :text="t('exercises.notesTip')" />
        </h2>
        <ul class="flex flex-col divide-y divide-warning/15">
            <li
                v-for="note in exercise.open_notes"
                :key="note.id"
                class="flex flex-wrap items-start gap-x-3 gap-y-2 py-2.5 first:pt-0 last:pb-0"
                data-note
            >
                <UBadge
                    :label="t(ABOUT[note.about].key)"
                    :icon="ABOUT[note.about].icon"
                    color="neutral"
                    variant="subtle"
                    class="mt-0.5 shrink-0"
                />
                <MarkdownView :html="note.text_html" class="min-w-48 flex-1 text-sm text-toned" />
                <div class="flex shrink-0 gap-1.5">
                    <UButton
                        v-if="hasFix(note)"
                        :label="t('exercises.showFix')"
                        icon="i-lucide-columns-2"
                        color="neutral"
                        variant="outline"
                        size="xs"
                        data-show-fix
                        @click="showFix(note)"
                    />
                    <UButton
                        v-if="hasFix(note)"
                        :label="t('exercises.apply')"
                        size="xs"
                        :disabled="!changeable"
                        data-apply
                        @click="apply(note)"
                    />
                    <UButton
                        :label="t('exercises.dismiss')"
                        color="neutral"
                        variant="ghost"
                        size="xs"
                        :disabled="!changeable"
                        data-dismiss
                        @click="dismiss(note)"
                    />
                </div>
            </li>
        </ul>
    </section>
</template>
