<script setup lang="ts">
/**
 * A short text with `code` in backticks shown as code, e.g. a rubric criterion
 * "Variable `alter` als `int` deklariert". Everything else stays plain text (no v-html);
 * line breaks are kept.
 */
import { computed } from "vue";

const props = defineProps<{ text: string }>();

/** Alternating: text, code, text, … ("a `b` c" → ["a ", "b", " c"]). */
const parts = computed<string[]>(() => props.text.split(/`([^`\n]+)`/));
</script>

<template>
    <span class="whitespace-pre-line">
        <template v-for="(part, index) in parts" :key="index">
            <code
                v-if="index % 2 === 1"
                class="rounded bg-accented/50 px-1 py-0.5 font-mono text-[0.88em]"
                >{{ part }}</code
            >
            <template v-else>{{ part }}</template>
        </template>
    </span>
</template>
