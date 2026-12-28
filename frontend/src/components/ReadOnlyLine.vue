<script setup lang="ts">
/** The one quiet line on an exam's pages that says why nothing can change there. */
defineProps<{ text: string }>();
</script>

<template>
    <p class="flex items-center gap-2 text-sm text-muted" data-read-only>
        <UIcon name="i-lucide-lock" class="size-4 shrink-0" />
        {{ text }}
    </p>
</template>
