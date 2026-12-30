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

/** The AI provider in one short line: its name with ✓ when logged in, or below it what to fix
 *  (linking to its settings). Its version only shows on hover; Settings › AI has the rest. The
 *  fake grader needs no login: its name is enough. */
const ai = computed<{
    name: string;
    full: string;
    status: "ok" | "issue" | null;
    issue: string;
    tone: "warning" | "error";
} | null>(() => {
    const found = health.value?.ai;
    if (!found) {
        return null;
    }
    const name: string = t(`ai.name.${found.provider}`);
    const full: string = found.version
        ? t("ai.withVersion", { name, version: found.version })
        : name;
    if (found.issue) {
        const date: string = found.issue.expires_at ? format.day(found.issue.expires_at) : "";
        const forToken = `apiStatus.issueToken.${found.issue.kind}`;
        const key: string =
            found.credentials === "token" && i18n.te(forToken)
                ? forToken
                : `apiStatus.issue.${found.issue.kind}`;
        const issue: string = t(key, { date, message: found.issue.message ?? "" });
        return { name, full, status: "issue", issue, tone: found.issue.severity };
    }
    const status = found.credentials === "not_needed" ? null : "ok";
    return { name, full, status, issue: "", tone: "warning" };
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
            <span class="text-sm font-medium text-default">
                {{ state.text }}
                <span v-if="health" class="text-xs font-normal text-muted">
                    · {{ t("apiStatus.details", { version: health.version }) }}
                </span>
                <UBadge
                    v-if="health?.dev_tools"
                    :label="t('apiStatus.dev')"
                    :title="t('apiStatus.devInfo')"
                    color="warning"
                    variant="subtle"
                    size="sm"
                    class="ms-1 align-middle"
                    data-dev
                />
            </span>
            <template v-if="ai">
                <span class="flex items-center gap-1 text-xs text-muted">
                    <span :title="ai.full" data-ai-name>{{ ai.name }}</span>
                    <span v-if="ai.status === 'ok'" :title="t('apiStatus.loggedIn')" data-ai-ok>
                        <UIcon
                            name="i-lucide-check"
                            class="size-3.5 shrink-0 align-middle text-success"
                            aria-hidden="true"
                        />
                        <span class="sr-only">{{ t("apiStatus.loggedIn") }}</span>
                    </span>
                </span>
                <RouterLink
                    v-if="ai.status === 'issue'"
                    to="/settings/ai"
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
            </template>
        </div>
    </div>
</template>
