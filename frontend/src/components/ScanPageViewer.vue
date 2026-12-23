<script setup lang="ts">
/**
 * One scanned page, large, with the pages before and after it (buttons, or the arrow keys).
 * `pages` are all pages of the strip in order, each with its title ("Copy 3 · Page 2 of 3")
 * and where it comes from ("messy.pdf, page 14").
 */
import { useEventListener } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ScanPage } from "@/api/scans";
import ScanPageImage from "@/components/ScanPageImage.vue";
import { shownRatio } from "@/scans";

export interface ViewerPage {
    page: ScanPage;
    title: string;
    description: string;
}

const props = defineProps<{ pages: ViewerPage[]; start: number }>();
const emit = defineEmits<{ close: [] }>();
const { t } = useI18n();

const index = ref<number>(Math.min(Math.max(props.start, 0), props.pages.length - 1));
const current = computed<ViewerPage | undefined>(() => props.pages[index.value]);

function go(by: -1 | 1): void {
    index.value = Math.min(Math.max(index.value + by, 0), props.pages.length - 1);
}

useEventListener(document, "keydown", (event: KeyboardEvent) => {
    if (event.key === "ArrowLeft") {
        event.preventDefault();
        go(-1);
    } else if (event.key === "ArrowRight") {
        event.preventDefault();
        go(1);
    }
});

/** As wide as the dialog allows, but never taller than 75 % of the window. */
const boxWidth = computed<string>(() => {
    if (!current.value) {
        return "100%";
    }
    return `min(100%, calc(75vh * ${String(shownRatio(current.value.page))}))`;
});
</script>

<template>
    <UModal
        :title="current?.title ?? ''"
        :description="current?.description"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-5xl' }"
    >
        <template #body>
            <div v-if="current" class="flex items-center gap-2">
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="lg"
                    :aria-label="t('scans.viewer.previous')"
                    :disabled="index === 0"
                    @click="go(-1)"
                />
                <div class="flex min-w-0 flex-1 flex-col items-center gap-3">
                    <ScanPageImage
                        :key="current.page.id"
                        :page="current.page"
                        full
                        :alt="current.title"
                        class="rounded-md shadow-sm ring-1 ring-default"
                        :class="{ 'opacity-50 grayscale': current.page.set_aside }"
                        :style="{ width: boxWidth }"
                    />
                    <div class="flex flex-wrap justify-center gap-2 text-sm">
                        <UBadge
                            v-if="current.page.set_aside"
                            icon="i-lucide-eye-off"
                            :label="t('scans.viewer.setAside')"
                            color="neutral"
                            variant="soft"
                        />
                        <UBadge
                            v-if="current.page.auto_rotated"
                            icon="i-lucide-rotate-cw"
                            :label="t('scans.strip.turned')"
                            color="info"
                            variant="soft"
                        />
                        <span class="text-muted tabular-nums"
                            >{{ index + 1 }} / {{ pages.length }}</span
                        >
                    </div>
                </div>
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="lg"
                    :aria-label="t('scans.viewer.next')"
                    :disabled="index === pages.length - 1"
                    @click="go(1)"
                />
            </div>
        </template>
    </UModal>
</template>
