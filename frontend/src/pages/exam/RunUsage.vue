<script setup lang="ts">
/**
 * Under a running grading run: how full the Claude subscription's 5-hour window is, as the
 * last call reported it, so the teacher sees whether the run fits before the window resets.
 * Only while TRACE grades with Claude Code.
 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchClaudeCode, type ClaudeCode, type UsageWindow } from "@/api/settings";
import UsageBar from "@/components/UsageBar.vue";
import { useFormat } from "@/composables/useFormat";

/** Each answer's call brings a new report; a run grades about one answer in 2 s. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
const format = useFormat();
const claude = ref<ClaudeCode>();

const window = computed<UsageWindow | null>(() =>
    claude.value?.in_use ? (claude.value.report?.five_hour ?? null) : null,
);

async function load(): Promise<void> {
    try {
        claude.value = await fetchClaudeCode();
    } catch {
        // Backend briefly unreachable: the next refresh shows it.
    }
}

let timer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
    void load();
    timer = setInterval(() => void load(), REFRESH_MS);
});
onBeforeUnmount(() => {
    clearInterval(timer);
});
</script>

<template>
    <div v-if="window && claude?.report" class="flex max-w-xl flex-col gap-1" data-run-usage>
        <UsageBar :label="t('claudeCode.fiveHourWindow')" :window="window" />
        <p class="text-xs text-dimmed">
            {{ t("claudeCode.usageAsOf", { moment: format.moment(claude.report.checked_at) }) }}
        </p>
    </div>
</template>
