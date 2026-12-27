<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";
import { useFormat } from "@/composables/useFormat";

/** Check again every 10 s, so a (re)started backend shows up without reloading the page. */
const REFRESH_MS = 10_000;

const i18n = useI18n();
const { t } = i18n;
const format = useFormat();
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

/** The AI provider in one or two short lines: its name and version, then logged in or what to
 *  fix (linking to its settings). The fake grader needs no login: its name is enough. */
const ai = computed<{
    name: string;
    status: "ok" | "issue" | null;
    issue: string;
    tone: "warning" | "error";
} | null>(() => {
    const found = health.value?.ai;
    if (!found) {
        return null;
    }
    const provider: string = t(`ai.name.${found.provider}`);
    const name: string = found.version
        ? t("ai.withVersion", { name: provider, version: found.version })
        : provider;
    if (found.issue) {
        const date: string = found.issue.expires_at ? format.day(found.issue.expires_at) : "";
        const forToken = `apiStatus.issueToken.${found.issue.kind}`;
        const key: string =
            found.credentials === "token" && i18n.te(forToken)
                ? forToken
                : `apiStatus.issue.${found.issue.kind}`;
        return { name, status: "issue", issue: t(key, { date }), tone: found.issue.severity };
    }
    const status = found.credentials === "not_needed" ? null : "ok";
    return { name, status, issue: "", tone: "warning" };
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
                {{ t("apiStatus.details", { version: health.version }) }}
            </span>
            <template v-if="ai">
                <span class="text-xs text-muted" data-ai-name>{{ ai.name }}</span>
                <RouterLink
                    v-if="ai.status === 'issue'"
                    :to="{ path: '/settings', hash: '#ai' }"
                    class="flex items-start gap-1 text-xs hover:underline"
                    :class="ai.tone === 'error' ? 'text-error' : 'text-warning'"
                    data-ai-issue
                >
                    <UIcon
                        :name="ai.tone === 'error' ? 'i-lucide-circle-alert' : 'i-lucide-clock'"
                        class="mt-px size-3.5 shrink-0"
                    />
                    {{ ai.issue }}
                </RouterLink>
                <span
                    v-else-if="ai.status === 'ok'"
                    class="flex items-center gap-1 text-xs text-muted"
                    data-ai-ok
                >
                    <UIcon name="i-lucide-check" class="size-3.5 shrink-0 text-success" />
                    {{ t("apiStatus.loggedIn") }}
                </span>
            </template>
        </div>
    </div>
</template>
