<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";

/** Check again every 10 s, so a (re)started backend shows up without reloading the page. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
const checked = ref(false);
const health = ref<Health | null>(null);

/** The dot and the first line: connected, not reachable, or still checking. */
const state = computed(() => {
    if (!checked.value) {
        return { dot: "bg-neutral-400 animate-pulse", text: t("apiStatus.checking") };
    }
    return health.value
        ? { dot: "bg-success", text: t("apiStatus.ok") }
        : { dot: "bg-error", text: t("apiStatus.unreachable") };
});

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
    <div class="flex items-start gap-2.5 px-2.5 py-1" role="status">
        <span :class="['mt-1.5 size-2 shrink-0 rounded-full', state.dot]" aria-hidden="true" />
        <div class="flex min-w-0 flex-col gap-0.5">
            <span class="text-sm font-medium text-default">{{ state.text }}</span>
            <span v-if="health" class="text-xs text-muted">
                {{
                    t("apiStatus.details", {
                        version: health.version,
                        backend: health.grader_backend,
                    })
                }}
            </span>
            <span
                v-if="cliStatus"
                class="text-xs"
                :class="cliStatus.ok ? 'text-muted' : 'text-warning'"
            >
                {{ cliStatus.text }}
            </span>
        </div>
    </div>
</template>
