<script setup lang="ts">
/** The contested answers with their reasons, by exercise: without names, and with the old and new
 * points only once they were compared. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { VetoItem } from "@/api/vetoes";
import { useFormat } from "@/composables/useFormat";

const props = defineProps<{ items: VetoItem[]; readOnly: boolean }>();
const emit = defineEmits<{ regrade: [id: number]; remove: [item: VetoItem] }>();

const { t } = useI18n();
const format = useFormat();

interface Group {
    exerciseId: number;
    title: string;
    items: VetoItem[];
}
/** The backend sorts them by exercise. */
const groups = computed<Group[]>(() => {
    const found = new Map<number, Group>();
    for (const item of props.items) {
        const label: string = item.variant
            ? `${item.variant} ${item.exercise_label}`
            : item.exercise_label;
        const group = found.get(item.exercise_id) ?? {
            exerciseId: item.exercise_id,
            title: [t("contested.exercise", { label }), item.exercise_title]
                .filter(Boolean)
                .join(" · "),
            items: [],
        };
        group.items.push(item);
        found.set(item.exercise_id, group);
    }
    return [...found.values()];
});

const points = (value: number | null): string => (value === null ? "–" : format.points(value));
function look({ points: change }: VetoItem): string {
    const by: number = (change?.after ?? 0) - (change?.before ?? 0);
    return by === 0 ? "text-muted" : by > 0 ? "text-success" : "text-error";
}
</script>

<template>
    <ul class="flex flex-col gap-3">
        <li
            v-for="group in groups"
            :key="group.exerciseId"
            class="rounded-lg ring-1 ring-default"
            :data-contested="group.exerciseId"
        >
            <h3
                class="rounded-t-lg border-b border-default bg-elevated px-4 py-2 font-medium text-highlighted"
            >
                {{ group.title }}
            </h3>
            <ul class="divide-y divide-default">
                <li
                    v-for="item in group.items"
                    :key="item.id"
                    class="flex items-start gap-4 px-4 py-3"
                    :data-item="item.id"
                >
                    <div class="flex min-w-0 flex-1 flex-col gap-1">
                        <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                            <span class="font-medium text-highlighted">{{
                                t("regions.copy", { n: item.copy_number })
                            }}</span>
                            <UBadge
                                v-if="item.state === 'regraded'"
                                :label="t('contested.regraded')"
                                color="success"
                                variant="subtle"
                                size="sm"
                            />
                            <UBadge
                                v-if="item.late"
                                :label="t('contested.late')"
                                color="warning"
                                variant="subtle"
                                size="sm"
                            />
                        </div>
                        <p class="text-sm break-words whitespace-pre-line text-toned">
                            {{ item.reason }}
                        </p>
                    </div>
                    <span
                        v-if="item.points"
                        class="shrink-0 leading-6 font-medium whitespace-nowrap tabular-nums"
                        :class="look(item)"
                        data-change
                        >{{ points(item.points.before) }} →
                        {{ points(item.points.after) }}
                        <span class="font-normal text-muted"
                            >/ {{ format.points(item.max_points) }}</span
                        ></span
                    >
                    <template v-else>
                        <span
                            class="shrink-0 text-xs leading-6 text-muted tabular-nums"
                            :title="t('contested.filedAt')"
                            >{{ format.moment(item.filed_at) }}</span
                        >
                        <UButton
                            v-if="!readOnly"
                            color="neutral"
                            variant="outline"
                            size="xs"
                            :label="
                                t(item.state === 'open' ? 'contested.regrade' : 'contested.correct')
                            "
                            :data-regrade="item.id"
                            @click="emit('regrade', item.id)"
                        />
                        <UButton
                            v-if="!readOnly && item.state === 'open'"
                            icon="i-lucide-x"
                            color="neutral"
                            variant="ghost"
                            size="xs"
                            :aria-label="t('contested.remove')"
                            :title="t('contested.remove')"
                            :data-remove="item.id"
                            @click="emit('remove', item)"
                        />
                    </template>
                </li>
            </ul>
        </li>
    </ul>
</template>
