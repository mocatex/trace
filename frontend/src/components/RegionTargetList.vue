<script setup lang="ts">
/**
 * The form's exercises, "Name" (the name box) and "Mask", beside the region editor: which
 * have no region yet, how many each has, and the one picked to draw (every drag then draws a
 * region for it).
 */
import { useI18n } from "vue-i18n";

import type { AssignOption } from "@/components/RegionAssignMenu.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { sameTarget, type Target } from "@/regions";

defineProps<{
    options: AssignOption[];
    picked: Target | null;
    /** Exercise id → how many regions it has. */
    counts: ReadonlyMap<number, number>;
    /** How many masks there are, and whether the name box is drawn (0 or 1). */
    hidden: { mask: number; name: number };
    /** How many exercises have no region yet. */
    missing: number;
    changeable: boolean;
}>();
const emit = defineEmits<{ pick: [target: Target] }>();
const { t } = useI18n();
</script>

<template>
    <section class="flex flex-col gap-2">
        <div class="flex items-baseline justify-between gap-2">
            <SectionTitle>{{ t("regions.exercises") }}</SectionTitle>
            <span
                class="text-sm"
                :class="missing > 0 ? 'text-warning' : 'text-success'"
                data-missing
            >
                {{
                    missing > 0
                        ? t("regions.missing", { n: missing }, missing)
                        : t("regions.allDrawn")
                }}
            </span>
        </div>
        <p class="text-sm text-muted">
            {{ changeable ? t("regions.pickHelp") : t("regions.listHelp") }}
        </p>
        <ul class="flex flex-col gap-1">
            <li
                v-for="option in options"
                :key="
                    option.target.kind === 'answer' ? option.target.exerciseId : option.target.kind
                "
            >
                <button
                    type="button"
                    class="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-start text-sm ring-inset transition-colors hover:bg-elevated"
                    :class="
                        picked && sameTarget(picked, option.target)
                            ? 'bg-elevated ring-2 ring-primary'
                            : ''
                    "
                    :aria-pressed="picked !== null && sameTarget(picked, option.target)"
                    :disabled="!changeable"
                    @click="emit('pick', option.target)"
                >
                    <span
                        class="size-3.5 shrink-0 rounded-sm ring-1 ring-accented"
                        :style="{ background: option.color }"
                    />
                    <span class="shrink-0 font-semibold text-highlighted">{{ option.label }}</span>
                    <span class="min-w-0 truncate text-muted">{{ option.detail }}</span>
                    <span class="ms-auto shrink-0 text-xs tabular-nums">
                        <span v-if="option.missing" class="text-warning">{{
                            t("regions.noRegion")
                        }}</span>
                        <span v-else class="text-dimmed">{{
                            option.target.kind === "answer"
                                ? (counts.get(option.target.exerciseId) ?? 0)
                                : hidden[option.target.kind]
                        }}</span>
                    </span>
                </button>
            </li>
        </ul>
    </section>
</template>
