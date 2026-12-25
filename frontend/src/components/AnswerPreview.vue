<script setup lang="ts">
/**
 * What the AI sees of one copy: each exercise's answer with its pseudonym, cut exactly as it's
 * sent (upright, with the margin, masks black). The pictures are cut afresh whenever this
 * opens, so they always match the current regions. A blank answer isn't sent: its badge says
 * so, and switches it (`editable`).
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { fetchAnswerSheets, type AnswerSheet } from "@/api/answerSheets";
import type { ExerciseSummary } from "@/api/exams";
import BlankBadge from "@/components/BlankBadge.vue";
import { useBlankChoice } from "@/composables/useBlankChoice";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    /** null while the copy's variant isn't known: it has no answers yet. */
    copyId: number | null;
    exercises: readonly ExerciseSummary[];
    colors: ReadonlyMap<number, string>;
    /** Whether answers may be marked blank or not: while the scans are open. */
    editable: boolean;
}>();
const { t } = useI18n();

const sheets = useResource<AnswerSheet[]>(() =>
    props.copyId === null ? Promise.resolve([]) : fetchAnswerSheets(props.copyId),
);

interface Row {
    exercise: ExerciseSummary;
    sheet: AnswerSheet | undefined;
}

const rows = computed<Row[]>(() => {
    const byExercise = new Map<number, AnswerSheet>(
        (sheets.data.value ?? []).map((sheet) => [sheet.exercise_id, sheet]),
    );
    return props.exercises.map((exercise) => ({ exercise, sheet: byExercise.get(exercise.id) }));
});

const { saving, choose } = useBlankChoice();

async function setBlank(sheet: AnswerSheet, blank: boolean): Promise<void> {
    const saved = await choose(sheet.id, blank);
    if (saved && sheets.data.value) {
        sheets.data.value = sheets.data.value.map((s) => (s.id === saved.id ? saved : s));
    }
}
</script>

<template>
    <UAlert
        v-if="copyId === null"
        color="neutral"
        variant="subtle"
        icon="i-lucide-info"
        :title="t('regions.aiView.unknownVariant')"
    />
    <UAlert
        v-else-if="sheets.error.value"
        color="error"
        variant="subtle"
        icon="i-lucide-circle-alert"
        :title="errorMessage(sheets.error.value)"
    />
    <div v-else-if="sheets.data.value" class="flex flex-col gap-8" data-answer-preview>
        <section
            v-for="{ exercise, sheet } in rows"
            :key="exercise.id"
            class="flex flex-col gap-3"
            data-answer
        >
            <header class="flex items-center gap-2">
                <span
                    class="size-3 shrink-0 rounded-sm ring-1 ring-accented"
                    :style="{ backgroundColor: colors.get(exercise.id) }"
                />
                <span class="font-semibold">{{ exercise.label }}</span>
                <span class="me-auto min-w-0 truncate text-muted">{{
                    exercise.title ?? exercise.task_start
                }}</span>
                <BlankBadge
                    v-if="sheet"
                    :blank="sheet"
                    :editable="editable"
                    :saving="saving === sheet.id"
                    class="shrink-0"
                    @change="(blank) => void setBlank(sheet, blank)"
                />
                <UTooltip v-if="sheet" :text="t('regions.aiView.pseudonymHelp')">
                    <UBadge
                        color="neutral"
                        variant="subtle"
                        icon="i-lucide-fingerprint"
                        class="shrink-0 font-mono"
                        :label="sheet.pseudonym"
                        :aria-label="t('regions.aiView.pseudonym', { pseudonym: sheet.pseudonym })"
                    />
                </UTooltip>
            </header>
            <p v-if="!sheet || sheet.parts.length === 0" class="text-sm text-muted">
                {{ t("regions.aiView.noRegion") }}
            </p>
            <template v-else>
                <figure
                    v-for="(part, index) in sheet.parts"
                    :key="index"
                    class="flex flex-col gap-1.5"
                >
                    <figcaption v-if="sheet.parts.length > 1" class="text-sm text-muted">
                        {{ t("regions.aiView.part", { n: index + 1, page: part.page }) }}
                    </figcaption>
                    <img
                        v-if="part.picture_url"
                        :src="part.picture_url"
                        :alt="
                            t('regions.aiView.pictureAlt', { label: exercise.label, n: index + 1 })
                        "
                        loading="lazy"
                        class="w-full rounded-sm bg-white ring-1 ring-default"
                        :class="{ 'opacity-50': sheet.is_blank }"
                    />
                    <p
                        v-else
                        class="rounded-sm border border-dashed border-default p-4 text-sm text-muted"
                    >
                        {{ t("regions.aiView.pageMissing", { page: part.page }) }}
                    </p>
                </figure>
            </template>
        </section>
    </div>
    <div v-else class="flex flex-col gap-6">
        <USkeleton v-for="n in exercises.length" :key="n" class="h-40 w-full" />
    </div>
</template>
