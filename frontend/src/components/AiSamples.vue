<script setup lang="ts">
/**
 * What the AI gets, as samples: one random answer per exercise (each variant), cut exactly as
 * it's sent and named only by its pseudonym. "Other samples" picks new ones. Each links to
 * that exercise's answers from every copy on the Regions step. `foldable`: starts folded (after
 * the confirmation it was checked already) and loads its samples only once opened.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam, ExamForm, ExerciseSummary } from "@/api/exams";
import { fetchSamples, type Sample } from "@/api/pseudonymization";
import BlankBadge from "@/components/BlankBadge.vue";
import { useResource } from "@/composables/useResource";
import { formsInUse } from "@/examState";
import { errorMessage } from "@/i18n";
import { exerciseColor } from "@/regions";
import { paths } from "@/router/paths";

const props = defineProps<{ exam: Exam; foldable?: boolean }>();
const { t } = useI18n();

const open = ref<boolean>(!props.foldable);

function randomSeed(): number {
    return Math.floor(Math.random() * 1_000_000);
}

const seed = ref<number>(randomSeed());
const samples = useResource<Sample[]>(() =>
    open.value ? fetchSamples(props.exam.id, seed.value) : Promise.resolve([]),
);

function toggle(): void {
    open.value = !open.value;
    if (open.value) {
        void samples.reload();
    }
}

function otherSamples(): void {
    seed.value = randomSeed();
    void samples.reload();
}

interface Shown {
    sample: Sample;
    exercise: ExerciseSummary | undefined;
    form: ExamForm | undefined;
    color: string;
}

/** Each exercise by id, with its form and its color (as on the Regions step). */
const exercises = computed<
    Map<number, { exercise: ExerciseSummary; form: ExamForm; color: string }>
>(
    () =>
        new Map(
            props.exam.forms.flatMap((form) =>
                form.exercises.map((exercise, index) => [
                    exercise.id,
                    { exercise, form, color: exerciseColor(index) },
                ]),
            ),
        ),
);

const shown = computed<Shown[]>(() =>
    (samples.data.value ?? []).map((sample) => {
        const found = exercises.value.get(sample.answer.exercise_id);
        return {
            sample,
            exercise: found?.exercise,
            form: found?.form,
            color: found?.color ?? "transparent",
        };
    }),
);

const variants = computed<boolean>(() => formsInUse(props.exam).length > 1);

function checkLink(exerciseId: number): string {
    return `${paths.exam(props.exam.id, "regions")}?check=${String(exerciseId)}`;
}
</script>

<template>
    <section class="flex flex-col gap-4" data-samples>
        <div class="flex flex-wrap items-start gap-x-4 gap-y-2">
            <div class="me-auto flex max-w-3xl flex-col gap-1">
                <h2 class="text-lg font-semibold text-highlighted">
                    <button
                        v-if="foldable"
                        type="button"
                        class="flex cursor-pointer items-center gap-1.5"
                        :aria-expanded="open"
                        data-samples-toggle
                        @click="toggle"
                    >
                        {{ t("gate.samples.title") }}
                        <UIcon
                            name="i-lucide-chevron-down"
                            class="size-5 text-muted transition-transform"
                            :class="open ? 'rotate-180' : ''"
                        />
                    </button>
                    <template v-else>{{ t("gate.samples.title") }}</template>
                </h2>
                <p v-if="open" class="text-muted">{{ t("gate.samples.description") }}</p>
            </div>
            <UButton
                v-if="open"
                icon="i-lucide-shuffle"
                color="neutral"
                variant="outline"
                :label="t('gate.samples.other')"
                :loading="samples.loading.value"
                :disabled="shown.length === 0"
                data-other-samples
                @click="otherSamples"
            />
        </div>

        <template v-if="!open" />
        <UAlert
            v-else-if="samples.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(samples.error.value)"
        />
        <p
            v-else-if="samples.data.value && shown.length === 0"
            class="rounded-xl border border-dashed border-default p-6 text-center text-muted"
        >
            {{ t("gate.samples.none") }}
        </p>
        <div v-else-if="samples.data.value" class="grid gap-4 xl:grid-cols-2">
            <article
                v-for="{ sample, exercise, form, color } in shown"
                :key="sample.answer.id"
                class="flex flex-col gap-3 rounded-xl border border-default p-4"
                data-sample
            >
                <header class="flex items-center gap-2">
                    <span
                        class="size-3 shrink-0 rounded-sm ring-1 ring-accented"
                        :style="{ backgroundColor: color }"
                    />
                    <span class="font-semibold">{{ exercise?.label }}</span>
                    <span class="me-auto min-w-0 truncate text-muted">{{
                        exercise?.title ?? exercise?.task_start
                    }}</span>
                    <UBadge
                        v-if="variants && form?.label"
                        color="neutral"
                        variant="outline"
                        class="shrink-0"
                        :label="t('gate.samples.variant', { label: form.label })"
                    />
                    <BlankBadge
                        v-if="sample.answer.is_blank"
                        :blank="sample.answer"
                        :editable="false"
                        class="shrink-0"
                    />
                    <UTooltip :text="t('regions.aiView.pseudonymHelp')">
                        <UBadge
                            color="neutral"
                            variant="subtle"
                            icon="i-lucide-fingerprint"
                            class="shrink-0 font-mono"
                            :label="sample.answer.pseudonym"
                            :aria-label="
                                t('regions.aiView.pseudonym', {
                                    pseudonym: sample.answer.pseudonym,
                                })
                            "
                            data-pseudonym
                        />
                    </UTooltip>
                </header>
                <img
                    v-for="(part, index) in sample.answer.parts"
                    :key="index"
                    :src="part.picture_url ?? undefined"
                    :alt="
                        t('regions.aiView.pictureAlt', {
                            label: exercise?.label ?? '',
                            n: index + 1,
                        })
                    "
                    loading="lazy"
                    class="mx-auto max-h-112 w-auto max-w-full rounded-sm bg-white ring-1 ring-default"
                    :class="{ 'opacity-50': sample.answer.is_blank }"
                />
                <footer class="flex justify-end">
                    <UTooltip :text="t('gate.samples.copyHelp')">
                        <UButton
                            :to="checkLink(sample.answer.exercise_id)"
                            color="neutral"
                            variant="link"
                            size="sm"
                            trailing-icon="i-lucide-arrow-right"
                            :label="t('gate.samples.copy', { copy: sample.copy_number })"
                        />
                    </UTooltip>
                </footer>
            </article>
        </div>
        <div v-else class="grid gap-4 xl:grid-cols-2">
            <USkeleton v-for="n in 2" :key="n" class="h-56 w-full rounded-xl" />
        </div>
    </section>
</template>
