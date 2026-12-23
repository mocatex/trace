<script setup lang="ts">
/** One scanned page, turned as it should be shown, in a box of its (turned) shape. */
import { computed } from "vue";

import type { ScanPage } from "@/api/scans";
import { pageLook, type PageLook } from "@/scans";

const props = defineProps<{
    page: ScanPage;
    /** The small picture (strip) or the full page (large view, large strip). */
    full?: boolean;
    alt: string;
}>();

const look = computed<PageLook>(() => pageLook(props.page));
</script>

<template>
    <div class="relative overflow-hidden bg-white" :style="{ aspectRatio: look.aspectRatio }">
        <img
            v-if="page.rendered"
            :src="full ? page.image_url : page.thumbnail_url"
            :alt="alt"
            loading="lazy"
            decoding="async"
            draggable="false"
            class="max-w-none object-contain select-none"
            :style="look.imageStyle"
        />
        <div v-else class="absolute inset-0 grid place-items-center bg-elevated">
            <UIcon name="i-lucide-loader-circle" class="size-5 animate-spin text-dimmed" />
        </div>
    </div>
</template>
