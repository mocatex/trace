<script setup lang="ts">
/** Points per criterion, with their comments if there are any: the AI's or the teacher's. */
import { useI18n } from "vue-i18n";

import type { CriterionPoints } from "@/api/grading";
import InlineCode from "@/components/InlineCode.vue";
import { useFormat } from "@/composables/useFormat";

defineProps<{ items: CriterionPoints[] }>();

const { t } = useI18n();
const format = useFormat();

function pointsOf(item: CriterionPoints): string {
    return item.max_points === null
        ? format.points(item.points)
        : t("results.points", {
              points: format.points(item.points),
              max: format.points(item.max_points),
          });
}
</script>

<template>
    <ul class="divide-y divide-default overflow-hidden rounded-lg ring-1 ring-default">
        <li
            v-for="item in items"
            :key="item.criterion_id"
            class="flex items-start gap-4 p-3"
            data-criterion
        >
            <div class="flex min-w-0 flex-1 flex-col gap-1">
                <InlineCode
                    class="text-sm font-medium text-highlighted"
                    :text="item.description || item.criterion_id"
                />
                <span v-if="item.comment" class="text-sm text-muted">{{ item.comment }}</span>
            </div>
            <span
                class="shrink-0 text-sm font-semibold tabular-nums"
                :class="
                    item.max_points !== null && item.points < item.max_points
                        ? 'text-warning'
                        : 'text-highlighted'
                "
                >{{ pointsOf(item) }}</span
            >
        </li>
    </ul>
</template>
