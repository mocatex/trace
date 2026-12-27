<script setup lang="ts">
/**
 * When the token in .env was created (Settings → AI provider, while Claude Code uses it).
 * Claude Code doesn't say when a token ends, so TRACE counts the year from this date and warns
 * 30 days before. Saved as soon as it's a date (or emptied).
 */
import { watchDebounced } from "@vueuse/core";
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { saveClaudeCode, type Ai } from "@/api/ai";
import DateInput from "@/components/DateInput.vue";
import InfoTip from "@/components/InfoTip.vue";
import { useFormat } from "@/composables/useFormat";
import { todayIso } from "@/format";
import { errorMessage } from "@/i18n";

const props = defineProps<{ ai: Ai }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const { t } = useI18n();
const format = useFormat();

const created = ref<string>(props.ai.claude_code?.token_created_on ?? "");
const saved = ref<boolean>(false);
const error = ref<string>();

watchDebounced(
    created,
    async (date) => {
        if (date === (props.ai.claude_code?.token_created_on ?? "")) {
            return;
        }
        if (date > todayIso()) {
            saved.value = false;
            error.value = t("ai.token.future");
            return;
        }
        try {
            emit(
                "changed",
                await saveClaudeCode({
                    token_created_on: date === "" ? null : date,
                    allow_extra_usage: props.ai.claude_code?.allow_extra_usage ?? false,
                }),
            );
            saved.value = true;
            error.value = undefined;
        } catch (caught: unknown) {
            saved.value = false;
            error.value = errorMessage(caught);
        }
    },
    { debounce: 600 },
);
</script>

<template>
    <div data-token-date>
        <UFormField :error="error">
            <template #label>
                <span class="inline-flex items-center gap-1.5">
                    {{ t("ai.token.createdOn") }}
                    <InfoTip :text="t('ai.token.hint')" />
                </span>
            </template>
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1">
                <DateInput v-model="created" class="w-44" />
                <span
                    v-if="ai.claude_code?.token_expires_at"
                    class="text-sm text-muted"
                    data-token-expires
                >
                    {{
                        t("ai.token.expires", { date: format.day(ai.claude_code.token_expires_at) })
                    }}
                </span>
                <span v-if="saved" class="flex items-center gap-1 text-sm text-success">
                    <UIcon name="i-lucide-check" class="size-4" />
                    {{ t("ai.token.saved") }}
                </span>
            </div>
        </UFormField>
    </div>
</template>
