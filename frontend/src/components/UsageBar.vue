<script setup lang="ts">
/** One of the subscription's usage windows, as the last call reported it: how full it is
 * and when it resets. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { UsageWindow } from "@/api/ai";
import { useFormat } from "@/composables/useFormat";

const props = defineProps<{ label: string; window: UsageWindow }>();

const { t } = useI18n();
const format = useFormat();

const percent = computed<number>(() => Math.round(props.window.used * 100));
const color = computed<"error" | "warning" | "primary">(() => {
    if (percent.value >= 100) {
        return "error";
    }
    return percent.value >= 80 ? "warning" : "primary";
});
</script>

<template>
    <div class="flex flex-col gap-1.5" data-usage-bar>
        <div class="flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
            <span class="text-default">{{ label }}</span>
            <span class="text-muted tabular-nums">
                {{ t("ai.used", { percent }) }}
                <template v-if="window.resets_at">
                    · {{ t("ai.resets", { moment: format.moment(window.resets_at) }) }}
                </template>
            </span>
        </div>
        <UProgress :model-value="Math.min(percent, 100)" :color="color" size="sm" />
    </div>
</template>
