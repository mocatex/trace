<script setup lang="ts">
/** The exercise beside its answers: the task and the sample solution, as in the reports, and,
 * folded, the rubric the AI grades with. */
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchExercise, type Exercise } from "@/api/exercises";
import MarkdownView from "@/components/MarkdownView.vue";
import RubricView from "@/components/RubricView.vue";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import type { Rubric } from "@/rubric";

import FoldedSection from "./FoldedSection.vue";

const props = defineProps<{ exerciseId: number }>();

const { t } = useI18n();

const exercise = useResource<Exercise>(() => fetchExercise(props.exerciseId));
watch(
    () => props.exerciseId,
    () => {
        exercise.data.value = undefined;
        void exercise.reload();
    },
);

/** The confirmed one: the latest grading uses. */
const rubric = computed<Rubric | undefined>(
    () => exercise.data.value?.rubric_versions.findLast((v) => v.confirmed_at !== null)?.rubric,
);
</script>

<template>
    <!-- Code wraps: the column is narrow, and scrolling sideways hides half a line. -->
    <aside
        class="flex flex-col gap-6 [&_pre]:wrap-anywhere [&_pre]:whitespace-pre-wrap [&_pre_code]:whitespace-pre-wrap"
        data-exercise-aside
    >
        <p v-if="exercise.error.value" class="text-sm text-error">
            {{ errorMessage(exercise.error.value) }}
        </p>
        <USkeleton v-else-if="!exercise.data.value" class="h-48 w-full" />
        <template v-else>
            <section class="flex flex-col gap-2">
                <h3 class="font-semibold text-highlighted">{{ t("results.task") }}</h3>
                <MarkdownView
                    class="text-sm"
                    :html="exercise.data.value.task_html"
                    :empty="t('results.noTask')"
                />
            </section>
            <section class="flex flex-col gap-2" data-sample-solution>
                <h3 class="font-semibold text-highlighted">{{ t("results.sampleSolution") }}</h3>
                <MarkdownView
                    class="text-sm"
                    :html="exercise.data.value.sample_solution_html"
                    :empty="t('results.noSampleSolution')"
                />
            </section>
            <FoldedSection v-if="rubric" icon="i-lucide-list-checks" data-aside-rubric>
                <template #title>{{ t("rubric.title") }}</template>
                <RubricView :rubric="rubric" />
            </FoldedSection>
        </template>
    </aside>
</template>
