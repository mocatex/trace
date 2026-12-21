<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";

/** Check again every 10 s, so a (re)started backend shows up without reloading the page. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
const checked = ref(false);
const health = ref<Health | null>(null);

async function check(): Promise<void> {
    health.value = await fetchHealth();
    checked.value = true;
}

let timer: ReturnType<typeof setInterval> | undefined;
onMounted(() => {
    void check();
    timer = setInterval(() => void check(), REFRESH_MS);
});
onUnmounted(() => {
    clearInterval(timer);
});
</script>

<template>
    <div class="flex flex-col gap-1">
        <UBadge v-if="!checked" color="neutral" variant="subtle" :label="t('apiStatus.checking')" />
        <UBadge v-else-if="health" color="success" variant="subtle" :label="t('apiStatus.ok')" />
        <UBadge v-else color="error" variant="subtle" :label="t('apiStatus.unreachable')" />
        <p v-if="health" class="text-xs text-muted">
            {{
                t("apiStatus.details", { version: health.version, backend: health.grader_backend })
            }}
        </p>
    </div>
</template>
