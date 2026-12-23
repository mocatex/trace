<script setup lang="ts">
/**
 * A task or sample solution as students will see it: HTML from TRACE's Markdown renderer
 * (in the backend, the same one the reports use), formulas drawn with KaTeX, code colored
 * by the stylesheet index.html loads from the backend. Links open in a new tab.
 */
import { useTemplateRef, watch } from "vue";

const props = defineProps<{ html: string; empty?: string }>();
const root = useTemplateRef<HTMLElement>("root");

/** Draws the formulas the renderer passed on (`.math`: `inline` within the text, else on a
 * line of their own); a formula with an error shows its LaTeX in red. KaTeX is loaded only
 * the first time a text has formulas. */
async function drawFormulas(element: HTMLElement): Promise<void> {
    const formulas: HTMLElement[] = [...element.querySelectorAll<HTMLElement>(".math")];
    if (formulas.length === 0) {
        return;
    }
    const [{ default: katex }] = await Promise.all([
        import("katex"),
        import("katex/dist/katex.min.css"),
    ]);
    for (const math of formulas) {
        katex.render(math.textContent, math, {
            displayMode: !math.classList.contains("inline"),
            throwOnError: false,
        });
    }
}

function finish(element: HTMLElement): void {
    for (const link of element.querySelectorAll("a")) {
        link.target = "_blank";
        link.rel = "noopener noreferrer";
    }
    void drawFormulas(element);
}

// After every new HTML: v-html has replaced the content, so the formulas are new too.
watch(
    [() => props.html, root],
    () => {
        if (root.value) {
            finish(root.value);
        }
    },
    { flush: "post" },
);
</script>

<template>
    <!-- HTML from TRACE's own renderer; raw HTML typed into the text stays text there. -->
    <!-- eslint-disable-next-line vue/no-v-html -->
    <div v-if="html.trim() !== ''" ref="root" class="markdown" v-html="html" />
    <p v-else class="text-muted italic">{{ empty }}</p>
</template>
