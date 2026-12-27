<script setup lang="ts">
/**
 * Settings → Claude Code: its version and login, the models it uses, what the last call
 * reported (the login's expiry, the usage windows, a failure) and "Check connection". With a
 * token login Claude Code says "logged in" for any token: only a call shows whether it works.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import {
    checkClaudeCode,
    fetchClaudeCode,
    type ClaudeCode,
    type ClaudeCodeIssue,
} from "@/api/settings";
import UsageBar from "@/components/UsageBar.vue";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

/** The sidebar's warning links here. */
const ANCHOR = "#claude-code";

const { t } = useI18n();
const toast = useToast();
const format = useFormat();
const route = useRoute();
const section = useTemplateRef<HTMLElement>("section");

const claude = ref<ClaudeCode>();
const loadError = ref<string>();
const checking = ref<boolean>(false);

const report = computed(() => claude.value?.report ?? null);
const issue = computed<ClaudeCodeIssue | null>(() => claude.value?.issue ?? null);

/** What's wrong and what to do about it, in the teacher's words. */
const issueText = computed<{ title: string; action: string } | null>(() => {
    const found: ClaudeCodeIssue | null = issue.value;
    if (!found || !claude.value) {
        return null;
    }
    const values = {
        version: claude.value.version ?? "",
        expected: claude.value.expected_version ?? "",
        date: found.expires_at ? format.day(found.expires_at) : "",
    };
    return {
        title: t(`claudeCode.issue.${found.kind}.title`, values),
        action: t(`claudeCode.issue.${found.kind}.action`, values),
    };
});

/** "logged in with your Claude account · expires on 15.01.2027", or "… with the token from
 *  .env" (a token reports no expiry). */
const login = computed<string>(() => {
    if (!claude.value?.logged_in) {
        return t("claudeCode.notLoggedIn");
    }
    const how: Record<string, string> = {
        "claude.ai": t("claudeCode.loggedInAccount"),
        oauth_token: t("claudeCode.loggedInToken"),
    };
    const text: string = how[claude.value.auth_method ?? ""] ?? t("claudeCode.loggedIn");
    const expires: string | null | undefined = report.value?.credential_expires_at;
    return expires ? `${text} · ${t("claudeCode.expiresOn", { date: format.day(expires) })}` : text;
});

function model(setting: { model: string; effort: string | null } | null): string {
    if (!setting) {
        return t("claudeCode.notChosen");
    }
    return setting.effort
        ? t("claudeCode.withEffort", { model: setting.model, effort: setting.effort })
        : setting.model;
}

async function load(): Promise<void> {
    try {
        claude.value = await fetchClaudeCode();
        loadError.value = undefined;
    } catch (error: unknown) {
        loadError.value = errorMessage(error);
    }
}

async function check(): Promise<void> {
    checking.value = true;
    try {
        claude.value = await checkClaudeCode();
        if (!claude.value.report?.problem) {
            toast.add({
                title: t("claudeCode.checkOk"),
                color: "success",
                icon: "i-lucide-circle-check",
            });
        }
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        checking.value = false;
    }
}

/** The page scrolls inside its card, so the browser doesn't follow the link's #anchor. */
async function showIfLinked(): Promise<void> {
    if (route.hash === ANCHOR) {
        await nextTick();
        section.value?.scrollIntoView({ block: "start" });
    }
}

onMounted(async () => {
    await load();
    await showIfLinked();
});
watch(() => route.hash, showIfLinked);
</script>

<template>
    <section
        id="claude-code"
        ref="section"
        class="grid scroll-mt-4 gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]"
        data-claude-code
    >
        <div class="flex flex-col gap-2">
            <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                <UIcon name="i-lucide-sparkles" class="size-4 text-muted" />
                {{ t("claudeCode.title") }}
            </h2>
            <p class="text-sm text-muted">{{ t("claudeCode.hint") }}</p>
        </div>

        <div class="flex max-w-xl flex-col gap-5">
            <UAlert v-if="loadError" color="error" variant="subtle" :title="loadError" />

            <p v-if="claude && !claude.in_container" class="text-sm text-muted" data-native>
                {{ t("claudeCode.native") }}
            </p>

            <template v-else-if="claude">
                <UAlert
                    v-if="issue && issueText"
                    :color="issue.severity"
                    variant="subtle"
                    :icon="issue.severity === 'error' ? 'i-lucide-circle-alert' : 'i-lucide-clock'"
                    :title="issueText.title"
                    data-claude-alert
                >
                    <template #description>
                        <p v-if="issue.message" class="font-mono text-xs break-words">
                            {{ issue.message }}
                        </p>
                        <p>{{ issueText.action }}</p>
                    </template>
                </UAlert>

                <dl class="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
                    <dt class="text-muted">{{ t("claudeCode.version") }}</dt>
                    <dd class="tabular-nums">{{ claude.version ?? "–" }}</dd>

                    <dt class="text-muted">{{ t("claudeCode.login") }}</dt>
                    <dd data-login>{{ login }}</dd>

                    <dt class="text-muted">{{ t("claudeCode.grading") }}</dt>
                    <dd class="break-words" data-grading-model>{{ model(claude.grading) }}</dd>

                    <dt class="text-muted">{{ t("claudeCode.preparing") }}</dt>
                    <dd class="break-words">
                        {{ model(claude.preparing) }}
                        <p
                            v-if="claude.models_from === 'built_in'"
                            class="mt-1 text-xs text-muted"
                            data-built-in-models
                        >
                            {{ t("claudeCode.builtInModels") }}
                        </p>
                    </dd>

                    <dt class="text-muted">{{ t("claudeCode.lastCall") }}</dt>
                    <dd data-last-call>
                        <template v-if="report">
                            {{
                                t(report.problem ? "claudeCode.failedAt" : "claudeCode.answered", {
                                    moment: format.moment(report.checked_at),
                                })
                            }}
                        </template>
                        <template v-else>{{ t("claudeCode.noCallYet") }}</template>
                    </dd>
                </dl>

                <div
                    v-if="report && (report.five_hour || report.seven_day)"
                    class="flex flex-col gap-3"
                    data-usage
                >
                    <UsageBar
                        v-if="report.five_hour"
                        :label="t('claudeCode.fiveHours')"
                        :window="report.five_hour"
                    />
                    <UsageBar
                        v-if="report.seven_day"
                        :label="t('claudeCode.sevenDays')"
                        :window="report.seven_day"
                    />
                    <p class="text-xs text-dimmed">
                        {{
                            t("claudeCode.usageAsOf", { moment: format.moment(report.checked_at) })
                        }}
                        <template v-if="report.using_extra_usage">
                            {{ t("claudeCode.extraUsage") }}
                        </template>
                    </p>
                </div>

                <div class="flex flex-wrap items-center gap-3">
                    <UButton
                        :label="t('claudeCode.check')"
                        icon="i-lucide-plug-zap"
                        color="neutral"
                        variant="outline"
                        :loading="checking"
                        data-check-claude
                        @click="check"
                    />
                    <span class="text-xs text-muted">{{ t("claudeCode.checkHint") }}</span>
                </div>
            </template>
        </div>
    </section>
</template>
