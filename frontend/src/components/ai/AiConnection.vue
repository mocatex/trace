<script setup lang="ts">
/**
 * Settings → AI → Connection: which AI grades (chosen when TRACE starts, TRACE_GRADER_BACKEND),
 * its login, what its last call reported, what to fix, and "Check connection"; for Claude Code
 * also the login from this page and the token's date. A new provider adds its part here.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { isInstalled } from "@/aiState";
import { checkAi, logout, type Ai, type AiIssue } from "@/api/ai";
import ClaudeLogin from "@/components/ai/ClaudeLogin.vue";
import ClaudeTokenDate from "@/components/ai/ClaudeTokenDate.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ ai: Ai }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const i18n = useI18n();
const { t } = i18n;
const toast = useToast();
const confirm = useConfirm();
const format = useFormat();

const checking = ref<boolean>(false);
const loggingOut = ref<boolean>(false);

const report = computed(() => props.ai.report);
const issue = computed<AiIssue | null>(() => props.ai.issue);
/** The fake grader needs no connection or login. */
const isFake = computed<boolean>(() => props.ai.provider === "fake");
/** It runs here and is installed: it can be logged in and asked. */
const usable = computed<boolean>(() => !isFake.value && isInstalled(props.ai));
const name = computed<string>(() => t(`ai.name.${props.ai.provider}`));

/** What's wrong and what to do about it, in the teacher's words; an expiry reads differently
 *  for the token (its own text where one exists). */
const issueText = computed<{ title: string; action: string } | null>(() => {
    const found: AiIssue | null = issue.value;
    if (!found) {
        return null;
    }
    const values = {
        version: props.ai.version ?? "",
        expected: props.ai.expected_version ?? "",
        date: found.expires_at ? format.day(found.expires_at) : "",
        message: found.message ?? "",
    };
    const key = `ai.issue.${found.kind}`;
    const token: boolean = props.ai.credentials === "token";
    const part = (field: "title" | "action"): string =>
        token && i18n.te(`${key}.${field}Token`) ? `${key}.${field}Token` : `${key}.${field}`;
    return { title: t(part("title"), values), action: t(part("action"), values) };
});

/** "logged in with your Claude account · expires on 15.01.2027". */
const login = computed<string>(() => {
    if (props.ai.credentials === "not_needed") {
        return "";
    }
    const text: string = t(`ai.credentials.${props.ai.credentials}`);
    const expires: string | null = props.ai.expires_at;
    return expires ? `${text} · ${t("ai.expiresOn", { date: format.day(expires) })}` : text;
});

/** `quiet`: no toast when it works (right after logging in, which has its own). */
async function check(quiet: boolean = false): Promise<void> {
    checking.value = true;
    try {
        const checked: Ai = await checkAi();
        emit("changed", checked);
        if (!checked.report?.problem && !quiet) {
            toast.add({
                title: t("ai.checkOk", { name: name.value }),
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

/** Checks the new login at once: the models it sees, the usage windows. */
async function loggedIn(found: Ai): Promise<void> {
    emit("changed", found);
    toast.add({ title: t("ai.loginFlow.done"), color: "success", icon: "i-lucide-circle-check" });
    await check(true);
}

async function logOut(): Promise<void> {
    const sure: boolean = await confirm({
        title: t("ai.loginFlow.logOutTitle"),
        description: t("ai.loginFlow.logOutText"),
        confirmLabel: t("ai.loginFlow.logOut"),
    });
    if (!sure) {
        return;
    }
    loggingOut.value = true;
    try {
        emit("changed", await logout());
        toast.add({ title: t("ai.loginFlow.loggedOut"), icon: "i-lucide-log-out" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        loggingOut.value = false;
    }
}

function changed(found: Ai): void {
    emit("changed", found);
}
</script>

<template>
    <SettingsSection
        :title="t('ai.connection')"
        :info="isFake ? t('ai.fakeInfo') : undefined"
        :icon="isFake ? 'i-lucide-flask-conical' : 'i-lucide-plug'"
        data-ai
    >
        <UAlert
            v-if="issue && issueText"
            :color="issue.severity"
            variant="subtle"
            :icon="issue.severity === 'error' ? 'i-lucide-circle-alert' : 'i-lucide-clock'"
            :title="issueText.title"
            data-ai-alert
        >
            <template #description>
                <p
                    v-if="issue.message && issue.kind !== 'downloading'"
                    class="font-mono text-xs break-words"
                >
                    {{ issue.message }}
                </p>
                <p>{{ issueText.action }}</p>
            </template>
        </UAlert>

        <dl class="grid grid-cols-[auto_1fr] gap-x-6 gap-y-2 text-sm">
            <dt class="text-muted">{{ t("ai.provider") }}</dt>
            <dd data-provider>
                {{ ai.version ? t("ai.withVersion", { name, version: ai.version }) : name }}
            </dd>

            <template v-if="usable">
                <dt class="text-muted">{{ t("ai.login") }}</dt>
                <dd class="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span data-login>{{ login }}</span>
                    <UButton
                        v-if="ai.credentials === 'login' && !ai.login"
                        :label="t('ai.loginFlow.logOut')"
                        icon="i-lucide-log-out"
                        color="neutral"
                        variant="link"
                        size="xs"
                        class="p-0"
                        :loading="loggingOut"
                        data-log-out
                        @click="logOut"
                    />
                </dd>

                <dt class="text-muted">{{ t("ai.lastCall") }}</dt>
                <dd data-last-call>
                    <template v-if="report">
                        {{
                            t(report.problem ? "ai.failedAt" : "ai.answered", {
                                moment: format.moment(report.checked_at),
                            })
                        }}
                    </template>
                    <template v-else>{{ t("ai.noCallYet") }}</template>
                </dd>
            </template>
        </dl>

        <template v-if="usable">
            <ClaudeLogin
                v-if="ai.can_log_in && (ai.credentials !== 'login' || ai.login)"
                :ai="ai"
                @changed="changed"
                @logged-in="loggedIn"
            />

            <ClaudeTokenDate
                v-if="ai.claude_code && ai.credentials === 'token'"
                :ai="ai"
                @changed="changed"
            />

            <UTooltip :text="t('ai.checkHint')">
                <UButton
                    :label="t('ai.check')"
                    icon="i-lucide-plug-zap"
                    color="neutral"
                    variant="outline"
                    class="self-start"
                    :loading="checking"
                    data-check-ai
                    @click="check()"
                />
            </UTooltip>
        </template>
    </SettingsSection>
</template>
