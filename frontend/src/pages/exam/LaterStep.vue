<script setup lang="ts">
/** A step that a later version of TRACE builds: what it will do, so the path is clear. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { STEPS, type Step } from "@/examSteps";

const { t } = useI18n();
const route = useRoute();
const step = computed<Step | undefined>(() => STEPS.find((s) => s.key === route.meta.step));
</script>

<template>
    <div
        v-if="step"
        class="flex flex-col items-center gap-3 rounded-xl border border-dashed border-default px-6 py-14 text-center"
    >
        <span class="flex size-12 items-center justify-center rounded-full bg-elevated">
            <UIcon :name="step.icon" class="size-6 text-dimmed" />
        </span>
        <h2 class="text-lg font-semibold text-highlighted">{{ t(`steps.${step.key}`) }}</h2>
        <p class="max-w-xl text-muted">{{ t(`steps.about.${step.key}`) }}</p>
        <UBadge
            :label="t('steps.later')"
            color="neutral"
            variant="subtle"
            icon="i-lucide-hourglass"
        />
    </div>
</template>
