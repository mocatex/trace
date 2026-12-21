<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";

/** Check again every 10 s, so a (re)started backend shows up without reloading the page. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
const checked = ref(false);
const health = ref<Health | null>(null);

/** Claude Code's version and login; only in Docker, where TRACE ships its own CLI. */
const cliStatus = computed(() => {
    const cli = health.value?.claude_cli;
    if (!cli) {
        return null;
    }
    if (cli.version === null) {
        return { text: t("apiStatus.cliMissing"), ok: false };
    }
    const login = t(cli.logged_in ? "apiStatus.loggedIn" : "apiStatus.notLoggedIn");
    return { text: t("apiStatus.cli", { version: cli.version, login }), ok: cli.logged_in };
});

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
        <p v-if="cliStatus" class="text-xs" :class="cliStatus.ok ? 'text-muted' : 'text-warning'">
            {{ cliStatus.text }}
        </p>
    </div>
</template>
