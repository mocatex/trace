<script setup lang="ts">
/**
 * Under a running grading run: how full the subscription's 5-hour window is, as the last call
 * reported it, so the teacher sees whether the run fits before the window resets. Only for a
 * provider that reports one (Claude Code).
 */
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchAi, type Ai, type UsageWindow } from "@/api/ai";
import UsageBar from "@/components/UsageBar.vue";
import { useFormat } from "@/composables/useFormat";

/** Each answer's call brings a new report; a run grades about one answer in 2 s. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
const format = useFormat();
const ai = ref<Ai>();

const window = computed<UsageWindow | null>(() => ai.value?.report?.five_hour ?? null);

async function load(): Promise<void> {
    try {
        ai.value = await fetchAi();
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
    <div v-if="window && ai?.report" class="flex max-w-xl flex-col gap-1" data-run-usage>
        <UsageBar :label="t('ai.fiveHourWindow')" :window="window" />
        <p class="text-xs text-dimmed">
            {{ t("ai.usageAsOf", { moment: format.moment(ai.report.checked_at) }) }}
        </p>
    </div>
</template>
