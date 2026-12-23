<script setup lang="ts">
/** A figure shown larger: at its size on screen, or smaller if the window is too narrow. */
import { useI18n } from "vue-i18n";

import type { Figure } from "@/api/figures";

defineProps<{ figure: Figure }>();
const emit = defineEmits<{ close: [] }>();

const { t } = useI18n();
</script>

<template>
    <UModal
        :title="figure.name"
        :description="t('figures.reference', { name: figure.name })"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-5xl' }"
    >
        <template #body>
            <div class="figure-backdrop grid place-items-center rounded-lg p-4">
                <img
                    :src="figure.url"
                    :alt="figure.name"
                    :width="Math.round(figure.width / figure.pixel_ratio)"
                    :height="Math.round(figure.height / figure.pixel_ratio)"
                    class="h-auto max-w-full"
                />
            </div>
            <p class="mt-3 text-sm text-muted">
                {{
                    t("figures.size", {
                        width: figure.width,
                        height: figure.height,
                    })
                }}
                <template v-if="figure.pixel_ratio > 1"> · {{ t("figures.retina") }}</template>
            </p>
        </template>
    </UModal>
</template>
