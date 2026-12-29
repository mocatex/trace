<script setup lang="ts">
/** A student's name in a table; a click opens the student panel. */
defineProps<{ name: string }>();
defineEmits<{ click: [] }>();
</script>

<template>
    <button
        type="button"
        class="rounded-sm text-start hover:text-primary hover:underline focus-visible:outline-2 focus-visible:outline-primary"
        data-student
        @click="$emit('click')"
    >
        {{ name }}
    </button>
</template>
