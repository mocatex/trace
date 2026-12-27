<script setup lang="ts">
/**
 * Settings → AI → Usage (Claude Code): how full the subscription's usage windows are, as the
 * last call reported, and whether a run may go on with paid extra usage once a window is full
 * (off: it pauses until the window resets).
 */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { saveClaudeCode, type Ai } from "@/api/ai";
import SavedNote from "@/components/SavedNote.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import UsageBar from "@/components/UsageBar.vue";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ ai: Ai }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const { t } = useI18n();
const format = useFormat();

const saving = ref<boolean>(false);
const saved = ref<boolean>(false);
const error = ref<string>();

/** Claude Code's options are saved all at once: the token's date stays as it is. */
async function allowExtraUsage(allow: boolean): Promise<void> {
    saving.value = true;
    try {
        emit(
            "changed",
            await saveClaudeCode({
                allow_extra_usage: allow,
                token_created_on: props.ai.claude_code?.token_created_on ?? null,
            }),
        );
        saved.value = true;
        error.value = undefined;
    } catch (caught: unknown) {
        saved.value = false;
        error.value = errorMessage(caught);
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <SettingsSection
        :title="t('ai.usage.title')"
        :info="t('ai.usage.info')"
        icon="i-lucide-gauge"
        data-ai-usage
    >
        <template #aside><SavedNote v-if="saved" /></template>

        <div
            v-if="ai.report && (ai.report.five_hour || ai.report.seven_day)"
            class="flex flex-col gap-3"
            data-usage
        >
            <UsageBar
                v-if="ai.report.five_hour"
                :label="t('ai.fiveHours')"
                :window="ai.report.five_hour"
            />
            <UsageBar
                v-if="ai.report.seven_day"
                :label="t('ai.sevenDays')"
                :window="ai.report.seven_day"
            />
            <p class="text-xs text-dimmed">
                {{ t("ai.usageAsOf", { moment: format.moment(ai.report.checked_at) }) }}
                <template v-if="ai.report.using_extra_usage">{{ t("ai.extraUsage") }}</template>
            </p>
        </div>
        <p v-else class="text-sm text-muted" data-no-usage>{{ t("ai.usage.unknown") }}</p>

        <UAlert v-if="error" color="error" variant="subtle" :title="error" />
        <USwitch
            v-if="ai.claude_code"
            :model-value="ai.claude_code.allow_extra_usage"
            :label="t('ai.usage.allowExtra')"
            :description="t('ai.usage.allowExtraHint')"
            :loading="saving"
            :disabled="saving"
            data-allow-extra
            @update:model-value="allowExtraUsage"
        />
    </SettingsSection>
</template>
