<script setup lang="ts">
/** A mention of something in a cell, e.g. the class of a course: the kind's icon in plain
 * grey before the text. Color stays for the things themselves (tiles), see kinds.ts. */
import { KINDS, type Kind } from "@/kinds";

defineProps<{ kind: Kind }>();
</script>

<template>
    <span class="inline-flex min-w-0 items-center gap-1.5">
        <UIcon :name="KINDS[kind].icon" class="size-4 shrink-0 text-dimmed" />
        <slot />
    </span>
</template>
