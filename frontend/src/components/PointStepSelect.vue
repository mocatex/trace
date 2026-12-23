<script setup lang="ts">
/** The point step: 0.25, 0.5 or 1; another step set through the API stays selectable. */
import type { SelectItem } from "@nuxt/ui";
import { computed } from "vue";

import { useFormat } from "@/composables/useFormat";

defineProps<{ disabled?: boolean }>();
const step = defineModel<number>({ required: true });

const format = useFormat();

const STEPS: number[] = [0.25, 0.5, 1];
const choices = computed<SelectItem[]>(() =>
    [...new Set([...STEPS, step.value])]
        .toSorted((a, b) => a - b)
        .map((value) => ({ label: format.points(value), value })),
);
</script>

<template>
    <USelect
        :model-value="step"
        :items="choices"
        :disabled="disabled"
        class="w-36"
        @update:model-value="(v: unknown) => (step = Number(v))"
    />
</template>
