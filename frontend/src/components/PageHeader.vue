<script setup lang="ts">
/**
 * The head of every page: on detail pages a breadcrumb back to the section ("Modules ›
 * m319"), then the kind's icon, a big title with badges, a line below and the page's
 * buttons on the right.
 */
import type { BreadcrumbItem } from "@nuxt/ui";

import KindIcon from "@/components/KindIcon.vue";
import type { Kind } from "@/kinds";

defineProps<{
    kind: Kind;
    title: string;
    subtitle?: string | null;
    /** Detail pages only: the way back, ending with this page. */
    trail?: BreadcrumbItem[];
}>();

defineSlots<{
    /** Next to the title, e.g. the term or "archived". */
    badges?: () => unknown;
    /** The line below the title with links or other markup; replaces `subtitle`. */
    subtitle?: () => unknown;
    /** On the right, e.g. "New class" or "Edit". */
    actions?: () => unknown;
}>();
</script>

<template>
    <header class="flex flex-col gap-4">
        <UBreadcrumb v-if="trail" :items="trail" color="neutral" :ui="{ link: 'text-sm' }" />
        <div class="flex flex-wrap items-center gap-x-5 gap-y-3">
            <KindIcon :kind="kind" size="lg" />
            <div class="flex min-w-0 flex-1 flex-col gap-1">
                <div class="flex flex-wrap items-center gap-2.5">
                    <h1 class="text-3xl font-semibold tracking-tight text-highlighted">
                        {{ title }}
                    </h1>
                    <slot name="badges" />
                </div>
                <p v-if="$slots.subtitle || subtitle" class="text-muted">
                    <slot name="subtitle">{{ subtitle }}</slot>
                </p>
            </div>
            <div v-if="$slots.actions" class="flex flex-wrap items-center gap-2">
                <slot name="actions" />
            </div>
        </div>
    </header>
</template>
