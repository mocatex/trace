<script setup lang="ts">
/** An exercise's observations or blank answers, as one line on the Review step like an answer to
 * check (ReviewAnswerCard). A click opens them, to look at and decide. */
defineProps<{ icon: string; label: string; state?: string; done: boolean }>();
const emit = defineEmits<{ open: [] }>();
</script>

<template>
    <button
        type="button"
        class="flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-start text-sm ring-1 ring-default transition hover:bg-elevated/60 hover:ring-primary focus-visible:outline-2 focus-visible:outline-primary"
        :class="{ 'bg-elevated/40': done }"
        :data-done="done"
        @click="emit('open')"
    >
        <UIcon :name="icon" class="size-4 shrink-0" :class="done ? 'text-dimmed' : 'text-muted'" />
        <span class="min-w-0 flex-1 truncate font-medium text-highlighted">{{ label }}</span>
        <span v-if="state" class="shrink-0 text-muted tabular-nums">{{ state }}</span>
        <UIcon
            :name="done ? 'i-lucide-check' : 'i-lucide-chevron-right'"
            class="size-4 shrink-0"
            :class="done ? 'text-primary' : 'text-dimmed'"
        />
    </button>
</template>
