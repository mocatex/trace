<script setup lang="ts">
/**
 * Markdown on the left, a live preview on the right, made by the same renderer as the
 * reports. Tab indents by four spaces, so code can be typed as it should look.
 */
import { watchDebounced } from "@vueuse/core";
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { renderMarkdown } from "@/api/markdown";
import MarkdownView from "@/components/MarkdownView.vue";
import { errorMessage } from "@/i18n";

/** `html`: the text as HTML when editing starts, so the preview is there at once. */
const props = defineProps<{ html: string; placeholder?: string }>();
const text = defineModel<string>({ required: true });

const { t } = useI18n();

const preview = ref<string>(props.html);
const error = ref<string>();

watchDebounced(
    text,
    async (typed) => {
        try {
            const html: string = await renderMarkdown(typed);
            if (typed === text.value) {
                preview.value = html; // an older answer doesn't replace a newer one
                error.value = undefined;
            }
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    },
    { debounce: 150 },
);

function indent(event: KeyboardEvent): void {
    if (event.target instanceof HTMLTextAreaElement) {
        const field: HTMLTextAreaElement = event.target;
        field.setRangeText("    ", field.selectionStart, field.selectionEnd, "end");
        text.value = field.value;
    }
}
</script>

<template>
    <div class="grid gap-4 lg:grid-cols-2">
        <div class="flex min-w-0 flex-col gap-1.5">
            <span class="text-xs font-medium tracking-wide text-muted uppercase">
                {{ t("markdown.source") }}
            </span>
            <UTextarea
                v-model="text"
                autoresize
                :rows="10"
                :placeholder="placeholder"
                autofocus
                class="w-full"
                :ui="{ base: 'font-mono text-sm leading-relaxed' }"
                @keydown.tab.exact.prevent="indent"
            />
            <p class="text-xs text-muted">{{ t("markdown.help") }}</p>
        </div>
        <div class="flex min-w-0 flex-col gap-1.5">
            <span class="text-xs font-medium tracking-wide text-muted uppercase">
                {{ t("markdown.preview") }}
            </span>
            <div class="rounded-lg border border-dashed border-default p-4">
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
                <MarkdownView v-else :html="preview" :empty="t('markdown.emptyPreview')" />
            </div>
        </div>
    </div>
</template>
