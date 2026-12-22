<script setup lang="ts">
/**
 * The points needed for each half mark (6.0 at the top, the pass mark 4.0 marked), and a
 * field to look up the mark for any points. Computed by the backend, so it follows the
 * same rounding as the real marks. Both follow the fields while they're typed in; a table
 * fetched before (the exam page fetches it ahead) shows at once.
 */
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchMarkScale, knownMarkScale, type MarkScale } from "@/api/marks";
import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ pointsForTopMark: number; pointStep: number }>();

const { t } = useI18n();
const format = useFormat();

const table = ref<MarkScale | undefined>(
    knownMarkScale({ pointsForTopMark: props.pointsForTopMark, pointStep: props.pointStep }),
);
const lookup = ref<number | null>(null);
const lookupMark = ref<number | null>(null);
const error = ref<string>();

/** Highest mark first, as on a printed mark table. */
const rows = computed(() => (table.value?.points_needed ?? []).toReversed());

/** Answers that arrive after the fields changed again are dropped. */
function stillAsked(top: number, step: number): boolean {
    return props.pointsForTopMark === top && props.pointStep === step;
}

// The table; the previous one stays until the new one is there, so nothing flickers.
watch(
    () => [props.pointsForTopMark, props.pointStep] as const,
    async ([top, step]) => {
        if (top <= 0) {
            return;
        }
        try {
            const scale: MarkScale = await fetchMarkScale({
                pointsForTopMark: top,
                pointStep: step,
            });
            if (stillAsked(top, step)) {
                table.value = scale;
                error.value = undefined;
            }
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    },
    { immediate: true },
);

// The looked-up mark.
watch(
    () => [props.pointsForTopMark, props.pointStep, lookup.value] as const,
    async ([top, step, points]) => {
        if (top <= 0 || points === null) {
            lookupMark.value = null;
            return;
        }
        try {
            const scale: MarkScale = await fetchMarkScale({
                pointsForTopMark: top,
                pointStep: step,
                points,
            });
            if (stillAsked(top, step) && lookup.value === points) {
                lookupMark.value = scale.mark ?? null;
                error.value = undefined;
            }
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    },
);
</script>

<template>
    <div class="flex flex-col gap-4">
        <UAlert v-if="error" color="error" variant="subtle" :title="error" />
        <p v-else-if="pointsForTopMark <= 0" class="text-sm text-muted">
            {{ t("examSettings.noScale") }}
        </p>
        <template v-else>
            <div class="overflow-hidden rounded-lg border border-default">
                <table class="w-full text-sm">
                    <thead class="bg-elevated/50 text-xs text-muted uppercase">
                        <tr>
                            <th class="px-3 py-1.5 text-start font-medium">
                                {{ t("examSettings.mark") }}
                            </th>
                            <th class="px-3 py-1.5 text-end font-medium">
                                {{ t("examSettings.pointsFrom") }}
                            </th>
                        </tr>
                    </thead>
                    <tbody class="divide-y divide-default">
                        <tr
                            v-for="row in rows"
                            :key="row.mark"
                            :class="row.mark === 4 ? 'bg-primary/10 font-medium' : ''"
                        >
                            <td class="px-3 py-1 tabular-nums">
                                {{ row.mark.toFixed(1) }}
                                <span v-if="row.mark === 4" class="ms-1 text-xs text-primary">
                                    {{ t("examSettings.passMark") }}
                                </span>
                            </td>
                            <td class="px-3 py-1 text-end tabular-nums">
                                {{ format.points(row.points) }}
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
            <UFormField :label="t('examSettings.lookup')">
                <div class="flex items-center gap-3">
                    <PointsInput
                        v-model="lookup"
                        :step="pointStep"
                        :placeholder="t('examSettings.lookupPlaceholder')"
                    />
                    <span class="text-muted">→</span>
                    <span class="text-lg font-semibold text-highlighted tabular-nums">
                        {{ lookupMark === null ? "–" : lookupMark.toFixed(2) }}
                    </span>
                </div>
            </UFormField>
        </template>
    </div>
</template>
