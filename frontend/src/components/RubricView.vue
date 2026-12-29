<script setup lang="ts">
/**
 * A rubric, read-only: criteria with their levels, common mistakes, accepted alternatives,
 * the follow-on rule and notes. Parts that are empty are left out.
 */
import { useI18n } from "vue-i18n";

import InlineCode from "@/components/InlineCode.vue";
import { useFormat } from "@/composables/useFormat";
import { pointsPlural } from "@/format";
import type { Rubric } from "@/rubric";

const props = defineProps<{ rubric: Rubric }>();

const { t } = useI18n();
const format = useFormat();

function points(value: number): string {
    return t("exercises.points", { points: format.points(value) }, pointsPlural(value));
}

/** "2 · Ausgabe …": the number of the criterion a mistake is deducted from. */
function criterionNumber(id: string): number | undefined {
    const index: number = props.rubric.criteria.findIndex((c) => c.id === id);
    return index < 0 ? undefined : index + 1;
}
</script>

<template>
    <div class="flex flex-col gap-5">
        <p v-if="rubric.criteria.length === 0" class="text-sm text-muted">
            {{ t("rubric.noCriteria") }}
        </p>
        <ol v-else class="flex flex-col gap-3">
            <li
                v-for="(criterion, index) in rubric.criteria"
                :key="criterion.id"
                class="rounded-xl border border-default bg-default p-4"
            >
                <div class="flex items-start gap-3">
                    <span
                        class="grid size-6 shrink-0 place-items-center rounded-full bg-elevated text-xs font-semibold text-toned"
                        >{{ index + 1 }}</span
                    >
                    <InlineCode
                        class="min-w-0 flex-1 text-highlighted"
                        :text="criterion.description || '—'"
                    />
                    <span class="shrink-0 font-semibold tabular-nums text-highlighted">
                        {{ points(criterion.max_points) }}
                    </span>
                </div>
                <ul v-if="criterion.levels.length > 0" class="ms-9 mt-3 flex flex-col gap-1.5">
                    <li
                        v-for="(level, levelIndex) in criterion.levels"
                        :key="levelIndex"
                        class="flex gap-3 text-sm text-muted"
                    >
                        <span class="w-24 shrink-0 whitespace-nowrap tabular-nums">{{
                            points(level.points)
                        }}</span>
                        <InlineCode class="min-w-0 flex-1" :text="level.when" />
                    </li>
                </ul>
            </li>
        </ol>

        <div v-if="rubric.common_mistakes.length > 0" class="flex flex-col gap-2">
            <h3 class="text-sm font-semibold text-highlighted">{{ t("rubric.mistakes") }}</h3>
            <ul class="flex flex-col gap-1.5">
                <li
                    v-for="(mistake, index) in rubric.common_mistakes"
                    :key="index"
                    class="flex gap-3 text-sm"
                >
                    <span class="w-28 shrink-0 whitespace-nowrap tabular-nums text-error">
                        − {{ points(mistake.deduction) }}
                    </span>
                    <span class="min-w-0 flex-1">
                        <InlineCode :text="mistake.description" />
                        <span
                            v-if="criterionNumber(mistake.criterion) !== undefined"
                            class="ms-2 text-muted"
                        >
                            ({{
                                t("rubric.criterion", {
                                    number: criterionNumber(mistake.criterion),
                                })
                            }})
                        </span>
                    </span>
                </li>
            </ul>
        </div>

        <div v-if="rubric.accepted_alternatives.length > 0" class="flex flex-col gap-2">
            <h3 class="text-sm font-semibold text-highlighted">{{ t("rubric.alternatives") }}</h3>
            <ul class="flex list-disc flex-col gap-1.5 ps-5 text-sm">
                <li v-for="(alternative, index) in rubric.accepted_alternatives" :key="index">
                    <InlineCode :text="alternative" />
                </li>
            </ul>
        </div>

        <div v-if="rubric.follow_on_errors" class="flex flex-col gap-2">
            <h3 class="text-sm font-semibold text-highlighted">{{ t("rubric.followOn") }}</h3>
            <InlineCode class="text-sm" :text="rubric.follow_on_errors" />
        </div>

        <div v-if="rubric.notes" class="flex flex-col gap-2">
            <h3 class="text-sm font-semibold text-highlighted">{{ t("rubric.notes") }}</h3>
            <InlineCode class="text-sm" :text="rubric.notes" />
        </div>

        <div v-if="rubric.clarification" class="flex flex-col gap-2" data-clarification>
            <h3 class="text-sm font-semibold text-highlighted">
                {{ t("rubric.clarification") }}
            </h3>
            <InlineCode class="text-sm" :text="rubric.clarification" />
        </div>
    </div>
</template>
