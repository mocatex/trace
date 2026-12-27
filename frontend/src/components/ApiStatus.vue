<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type Health } from "@/api/health";
import { useFormat } from "@/composables/useFormat";

/** Check again every 10 s, so a (re)started backend shows up without reloading the page. */
const REFRESH_MS = 10_000;

const { t } = useI18n();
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

/** Claude Code in two short lines (its version; logged in, or what to fix, linking to its
 *  settings); only in Docker, where TRACE ships its own CLI. */
const claude = computed<{ name: string; issue: string | null; tone: "warning" | "error" } | null>(
    () => {
        const cli = health.value?.claude_cli;
        if (!cli) {
            return null;
        }
        const name: string = cli.version
            ? t("apiStatus.cliVersion", { version: cli.version })
            : t("apiStatus.cliName");
        const issue = health.value?.claude_issue;
        if (!issue) {
            return { name, issue: null, tone: "warning" };
        }
        const date: string = issue.expires_at ? format.day(issue.expires_at) : "";
        return { name, issue: t(`apiStatus.issue.${issue.kind}`, { date }), tone: issue.severity };
    },
);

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
            <template v-if="claude">
                <span class="text-xs text-muted" data-claude-name>{{ claude.name }}</span>
                <RouterLink
                    v-if="claude.issue"
                    :to="{ path: '/settings', hash: '#claude-code' }"
                    class="flex items-start gap-1 text-xs hover:underline"
                    :class="claude.tone === 'error' ? 'text-error' : 'text-warning'"
                    data-claude-issue
                >
                    <UIcon
                        :name="claude.tone === 'error' ? 'i-lucide-circle-alert' : 'i-lucide-clock'"
                        class="mt-px size-3.5 shrink-0"
                    />
                    {{ claude.issue }}
                </RouterLink>
                <span v-else class="flex items-center gap-1 text-xs text-muted" data-claude-ok>
                    <UIcon name="i-lucide-check" class="size-3.5 shrink-0 text-success" />
                    {{ t("apiStatus.loggedIn") }}
                </span>
            </template>
        </div>
    </div>
</template>
