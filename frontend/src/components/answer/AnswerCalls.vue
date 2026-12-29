<script setup lang="ts">
/** The AI calls behind an answer's grades, folded, each with its raw answer on request. */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerCall } from "@/api/grading";
import { useFormat } from "@/composables/useFormat";

import FoldedSection from "./FoldedSection.vue";

defineProps<{ calls: AnswerCall[] }>();

const { t } = useI18n();
const format = useFormat();

/** Calls shown with their raw answer. */
const rawShown = ref<Set<number>>(new Set());
function toggleRaw(id: number): void {
    const next = new Set(rawShown.value);
    if (!next.delete(id)) {
        next.add(id);
    }
    rawShown.value = next;
}

function color(call: AnswerCall): "success" | "warning" | "error" {
    return call.status === "ok" ? "success" : call.status === "invalid" ? "warning" : "error";
}

/** "claude-… · grade_v3 · 1200 tokens in, 140 out · 4.2 s" */
function facts(call: AnswerCall): string {
    const parts: string[] = [call.model ?? call.backend, call.prompt_version];
    if (call.input_tokens !== null) {
        parts.push(
            t("results.calls.tokens", {
                input: call.input_tokens,
                output: call.output_tokens ?? 0,
            }),
        );
    }
    if (call.duration_ms !== null) {
        const s: string = format.points(Math.round(call.duration_ms / 100) / 10);
        parts.push(t("results.calls.seconds", { s }));
    }
    return parts.join(" · ");
}

/** The raw answer laid out, when it's JSON (as from every grader so far). */
function raw(text: string): string {
    try {
        return JSON.stringify(JSON.parse(text), null, 2);
    } catch {
        return text;
    }
}
</script>

<template>
    <FoldedSection icon="i-lucide-cpu" quiet data-calls>
        <template #title>{{ t("results.calls.title", { n: calls.length }) }}</template>
        <ul class="flex flex-col gap-3">
            <li
                v-for="call in calls"
                :key="call.id"
                class="flex flex-col gap-1.5 text-sm"
                data-call
            >
                <div class="flex flex-wrap items-center gap-2">
                    <span class="font-medium text-highlighted">{{
                        t("results.calls.attempt", { n: call.attempt })
                    }}</span>
                    <UBadge
                        :color="color(call)"
                        variant="subtle"
                        size="sm"
                        :label="t(`results.calls.status.${call.status}`)"
                    />
                    <UBadge
                        v-if="call.of_grade"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        :label="t('results.calls.ofGrade')"
                    />
                    <span class="text-muted">{{ format.moment(call.created_at) }}</span>
                </div>
                <p class="text-muted">{{ facts(call) }}</p>
                <p v-if="call.error" class="text-warning">{{ call.error }}</p>
                <div v-if="call.response_raw">
                    <UButton
                        :label="
                            rawShown.has(call.id)
                                ? t('results.calls.hideRaw')
                                : t('results.calls.showRaw')
                        "
                        color="neutral"
                        variant="link"
                        size="sm"
                        class="px-0"
                        data-raw-toggle
                        @click="toggleRaw(call.id)"
                    />
                    <pre
                        v-if="rawShown.has(call.id)"
                        class="mt-1 max-h-80 overflow-auto rounded-lg bg-elevated p-3 font-mono text-xs whitespace-pre-wrap"
                        data-raw
                        >{{ raw(call.response_raw) }}</pre>
                </div>
            </li>
        </ul>
    </FoldedSection>
</template>
