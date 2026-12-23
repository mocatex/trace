<script setup lang="ts">
/**
 * A small label with a line, above a group of sections on a page ("EXERCISE ────"). When
 * the groups stand one below the other, it divides them.
 */
defineProps<{ label: string; icon?: string }>();
</script>

<template>
    <div class="flex items-center gap-2 text-xs font-semibold tracking-wider text-muted uppercase">
        <UIcon v-if="icon" :name="icon" class="size-3.5 shrink-0" />
        <span>{{ label }}</span>
        <span class="h-px flex-1 bg-(--ui-border)" />
    </div>
</template>
