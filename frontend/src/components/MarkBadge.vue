<script setup lang="ts">
/** A mark on its color; a provisional one only has the color as a frame. */
import { MARK_TEXT, markColor } from "@/markColors";

defineProps<{ mark: number; digits?: number; provisional?: boolean }>();
</script>

<template>
    <span
        class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center font-semibold tabular-nums"
        :class="provisional ? 'border-2 border-dashed text-highlighted' : 'border-2'"
        :style="
            provisional
                ? { borderColor: markColor(mark) }
                : {
                      backgroundColor: markColor(mark),
                      borderColor: markColor(mark),
                      color: MARK_TEXT,
                  }
        "
        >{{ mark.toFixed(digits ?? 2) }}</span
    >
</template>
