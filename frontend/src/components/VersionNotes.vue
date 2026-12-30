<script setup lang="ts">
/** What's new in one or more versions, the newest first. */
import type { VersionNotes } from "@/api/updates";
import MarkdownView from "@/components/MarkdownView.vue";

defineProps<{ versions: VersionNotes[]; empty: string }>();
</script>

<template>
    <div class="flex flex-col gap-6">
        <section v-for="notes in versions" :key="notes.version" class="flex flex-col gap-2">
            <h3 v-if="versions.length > 1" class="font-semibold text-highlighted">
                {{ notes.version }}
            </h3>
            <MarkdownView :html="notes.html" :empty="empty" />
        </section>
        <p v-if="versions.length === 0" class="text-sm text-muted italic">{{ empty }}</p>
    </div>
</template>
