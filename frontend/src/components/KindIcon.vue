<script setup lang="ts">
/** The icon of a kind (class, module, course, …) on a tile in the kind's color. */
import { KINDS, type Kind } from "@/kinds";

const { kind, size = "md" } = defineProps<{ kind: Kind; size?: "sm" | "md" | "lg" }>();

const SIZES = {
    sm: { box: "size-7 rounded-md", icon: "size-4" },
    md: { box: "size-9 rounded-lg", icon: "size-5" },
    lg: { box: "size-14 rounded-xl", icon: "size-7" },
} as const;
</script>

<template>
    <span
        :class="[
            'inline-flex shrink-0 items-center justify-center',
            KINDS[kind].tile,
            KINDS[kind].text,
            SIZES[size].box,
        ]"
        aria-hidden="true"
    >
        <UIcon :name="KINDS[kind].icon" :class="SIZES[size].icon" />
    </span>
</template>
