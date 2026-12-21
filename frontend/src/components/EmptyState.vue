<script setup lang="ts">
/** A dashed box with an icon and a short text: nothing here (yet). */
defineProps<{ icon: string; text: string }>();
</script>

<template>
    <div
        class="flex flex-col items-center gap-3 rounded-xl border border-dashed border-default px-6 py-12 text-center text-muted"
    >
        <span class="flex size-12 items-center justify-center rounded-full bg-elevated">
            <UIcon :name="icon" class="size-6 text-dimmed" />
        </span>
        <p>{{ text }}</p>
    </div>
</template>
