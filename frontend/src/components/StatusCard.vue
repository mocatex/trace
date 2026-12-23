<script setup lang="ts">
/**
 * Where something stands, in a card as high as the link cards beside it: an icon, a short
 * title and one line below (the full line shows on hover). With `to` the whole card is a
 * link to where the work continues, with an arrow like the link cards.
 */
import { RouterLink } from "vue-router";

export type Tone = "success" | "warning" | "neutral";

defineProps<{
    tone: Tone;
    icon: string;
    title: string;
    text: string;
    /** The line below in amber, e.g. what grading still needs. */
    textWarns?: boolean;
    to?: string;
}>();

const CARD: Record<Tone, string> = {
    success: "border-success/30 bg-success/10",
    warning: "border-warning/30 bg-warning/10",
    neutral: "border-default bg-elevated/50",
};
const ICON: Record<Tone, string> = {
    success: "text-success",
    warning: "text-warning",
    neutral: "text-muted",
};
</script>

<template>
    <component
        :is="to ? RouterLink : 'div'"
        v-bind="to ? { to } : {}"
        :class="[
            'group flex h-16 min-w-0 items-center gap-3 rounded-lg border px-3',
            CARD[tone],
            to
                ? 'transition-colors hover:border-accented focus-visible:outline-2 focus-visible:outline-primary'
                : '',
        ]"
    >
        <UIcon :name="icon" :class="['size-6 shrink-0', ICON[tone]]" />
        <span class="flex min-w-0 flex-1 flex-col">
            <span class="truncate font-medium text-highlighted">{{ title }}</span>
            <span
                :title="text"
                :class="['truncate text-sm', textWarns ? 'text-warning' : 'text-muted']"
            >
                {{ text }}
            </span>
        </span>
        <UIcon
            v-if="to"
            name="i-lucide-chevron-right"
            class="size-5 shrink-0 text-dimmed transition-transform group-hover:translate-x-0.5 group-hover:text-default"
        />
    </component>
</template>
