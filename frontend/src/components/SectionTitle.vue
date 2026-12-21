<script setup lang="ts">
/** The heading of a section on a page, e.g. "Courses", with an optional count. */
defineProps<{ count?: number }>();
</script>

<template>
    <h2 class="flex items-center gap-2 text-lg font-semibold text-highlighted">
        <slot />
        <UBadge
            v-if="count !== undefined"
            :label="String(count)"
            color="neutral"
            variant="soft"
            size="sm"
        />
    </h2>
</template>
