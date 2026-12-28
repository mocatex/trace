<script setup lang="ts">
/**
 * An AI note's suggested fix beside what the exercise has now: the task or the sample
 * solution as it will look, or the rubric. Closes with true for "Apply".
 */
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exercise, ExerciseNote } from "@/api/exercises";
import { renderMarkdown } from "@/api/markdown";
import MarkdownView from "@/components/MarkdownView.vue";
import RubricView from "@/components/RubricView.vue";
import type { Rubric } from "@/rubric";

const props = defineProps<{ exercise: Exercise; note: ExerciseNote; changeable: boolean }>();
const emit = defineEmits<{ close: [apply?: boolean] }>();
const { t } = useI18n();

const ABOUT: Record<ExerciseNote["about"], string> = {
    task: "exercises.aboutTask",
    solution: "exercises.aboutSolution",
    rubric: "exercises.aboutRubric",
};
const about = computed<string>(() => t(ABOUT[props.note.about]));

/** The text the fix replaces, as it looks now. */
const htmlNow = computed<string>(() =>
    props.note.suggested_task === null
        ? props.exercise.sample_solution_html
        : props.exercise.task_html,
);

/** The rubric now: the draft, or else the newest confirmed version. */
const rubricNow = computed<Rubric | undefined>(() => props.exercise.rubric_versions.at(-1)?.rubric);

const suggestedHtml = ref<string>("");
onMounted(async () => {
    const text: string | null = props.note.suggested_task ?? props.note.suggested_solution;
    if (text !== null) {
        suggestedHtml.value = await renderMarkdown(text, props.exercise.id);
    }
});
</script>

<template>
    <UModal
        :title="t('exercises.fixTitle', { about })"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-6xl' }"
    >
        <template #body>
            <MarkdownView :html="note.text_html" class="mb-5 text-sm text-toned" />
            <div class="grid gap-6 md:grid-cols-2">
                <section class="flex min-w-0 flex-col gap-2">
                    <h3 class="text-xs font-medium text-muted uppercase">
                        {{ t("exercises.fixNow") }}
                    </h3>
                    <template v-if="note.about === 'rubric'">
                        <RubricView v-if="rubricNow" :rubric="rubricNow" />
                        <p v-else class="text-sm text-dimmed italic">
                            {{ t("exercises.fixEmpty") }}
                        </p>
                    </template>
                    <MarkdownView v-else :html="htmlNow" :empty="t('exercises.fixEmpty')" />
                </section>
                <section
                    class="flex min-w-0 flex-col gap-2 rounded-xl bg-primary/5 p-3 ring-1 ring-primary/25"
                    data-suggested
                >
                    <h3 class="text-xs font-medium text-primary uppercase">
                        {{ t("exercises.fixSuggested") }}
                    </h3>
                    <RubricView v-if="note.suggested_rubric" :rubric="note.suggested_rubric" />
                    <MarkdownView v-else :html="suggestedHtml" :empty="t('exercises.fixEmpty')" />
                </section>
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
                    icon="i-lucide-check"
                    :label="t('exercises.apply')"
                    :disabled="!changeable"
                    @click="emit('close', true)"
                />
            </div>
        </template>
    </UModal>
</template>
