<script setup lang="ts">
/**
 * A small grey (i) beside a heading or a field's label: its text shows on hover or keyboard
 * focus. For a short explanation (1–2 sentences) that helps now and then but needn't be on the
 * page all the time. The slot goes below the text, e.g. for a link.
 */
defineProps<{ text: string }>();

/** Room for two short lines; the tooltip's own style is one line of a few words. */
const TIP_UI = { content: "h-auto max-w-72 px-3 py-2" } as const;
</script>

<template>
    <UTooltip :text="text" :ui="TIP_UI" :delay-duration="150">
        <button
            type="button"
            class="inline-flex shrink-0 cursor-help rounded-full align-middle text-dimmed hover:text-muted focus-visible:text-muted focus-visible:outline-2 focus-visible:outline-primary"
            :aria-label="text"
            data-info
        >
            <UIcon name="i-lucide-info" class="size-3.5" />
        </button>
        <template #content>
            <span class="text-xs leading-snug font-normal whitespace-normal">
                {{ text }}
                <slot />
            </span>
        </template>
    </UTooltip>
</template>
