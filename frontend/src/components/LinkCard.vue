<script setup lang="ts">
/**
 * A clickable card that opens something (a course, a class, a module): its kind's icon, a
 * title with an optional prefix ("Class:") and a line below, a badge and an arrow. All
 * cards have the same height, with or without the line below.
 */
import KindIcon from "@/components/KindIcon.vue";
import type { Kind } from "@/kinds";

defineProps<{
    to: string;
    /** What opens when clicked; decides the icon. */
    kind: Kind;
    title: string;
    /** Says what the title is, e.g. "Class" (shown as "Class: INF23a"). */
    prefix?: string;
    /** Line below the title, e.g. the module's name. */
    subtitle?: string | null;
    /** Shown on the right, e.g. the term. */
    badge?: string;
    /** Shown next to the title, e.g. "archived". */
    note?: string | null;
}>();
</script>

<template>
    <ULink
        :to="to"
        raw
        class="group flex h-16 min-w-0 items-center gap-3 rounded-lg border border-default bg-default px-3 whitespace-normal transition-colors hover:border-accented hover:bg-elevated/60 focus-visible:outline-2 focus-visible:outline-primary"
    >
        <KindIcon :kind="kind" size="sm" />
        <span class="flex min-w-0 flex-1 flex-col">
            <span class="flex min-w-0 items-center gap-1.5">
                <span v-if="prefix" class="shrink-0 text-muted">{{ prefix }}:</span>
                <span class="truncate font-medium text-highlighted" :title="title">{{
                    title
                }}</span>
                <UBadge v-if="note" :label="note" color="neutral" variant="subtle" size="sm" />
            </span>
            <span v-if="subtitle" class="truncate text-sm text-muted" :title="subtitle">{{
                subtitle
            }}</span>
        </span>
        <UBadge v-if="badge" :label="badge" color="neutral" variant="subtle" />
        <UIcon
            name="i-lucide-chevron-right"
            class="size-5 shrink-0 text-dimmed transition-transform group-hover:translate-x-0.5 group-hover:text-default"
        />
    </ULink>
</template>
