<script setup lang="ts">
/**
 * Settings → AI provider: which AI grades (chosen when TRACE starts, TRACE_GRADER_BACKEND), its
 * connection and login, the models it uses, what its last call reported (expiry, usage
 * windows, a failure), "Check connection", and the provider's own parts: Claude Code's login
 * and token date, the fake grader's options. A new provider adds its part here.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, nextTick, onMounted, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";

import { checkAi, fetchAi, logout, type Ai, type AiIssue, type ModelChoice } from "@/api/ai";
import ClaudeLogin from "@/components/ai/ClaudeLogin.vue";
import ClaudeTokenDate from "@/components/ai/ClaudeTokenDate.vue";
import FakeGraderOptions from "@/components/ai/FakeGraderOptions.vue";
import UsageBar from "@/components/UsageBar.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

/** The sidebar's warning links here. */
const ANCHOR = "#ai";

const i18n = useI18n();
const { t } = i18n;
const toast = useToast();
const confirm = useConfirm();
const format = useFormat();
const route = useRoute();
const section = useTemplateRef<HTMLElement>("section");

const ai = ref<Ai>();
const loadError = ref<string>();
const checking = ref<boolean>(false);
const loggingOut = ref<boolean>(false);

const report = computed(() => ai.value?.report ?? null);
const issue = computed<AiIssue | null>(() => ai.value?.issue ?? null);
/** The fake grader needs no connection, login or models: only its options. */
const isFake = computed<boolean>(() => ai.value?.provider === "fake");
const name = computed<string>(() => (ai.value ? t(`ai.name.${ai.value.provider}`) : ""));

/** What's wrong and what to do about it, in the teacher's words; an expiry reads differently
 *  for the token (its own text where one exists). */
const issueText = computed<{ title: string; action: string } | null>(() => {
    const found: AiIssue | null = issue.value;
    if (!found || !ai.value) {
        return null;
    }
    const values = {
        version: ai.value.version ?? "",
        expected: ai.value.expected_version ?? "",
        date: found.expires_at ? format.day(found.expires_at) : "",
    };
    const key = `ai.issue.${found.kind}`;
    const token: boolean = ai.value.credentials === "token";
    const part = (field: "title" | "action"): string =>
        token && i18n.te(`${key}.${field}Token`) ? `${key}.${field}Token` : `${key}.${field}`;
    return { title: t(part("title"), values), action: t(part("action"), values) };
});

/** "logged in with your Claude account · expires on 15.01.2027". */
const login = computed<string>(() => {
    if (!ai.value || ai.value.credentials === "not_needed") {
        return "";
    }
    const text: string = t(`ai.credentials.${ai.value.credentials}`);
    const expires: string | null = ai.value.expires_at;
    return expires ? `${text} · ${t("ai.expiresOn", { date: format.day(expires) })}` : text;
});

function model(choice: ModelChoice | null): string {
    if (!choice) {
        return t("ai.notChosen");
    }
    return choice.effort
        ? t("ai.withEffort", { model: choice.model, effort: choice.effort })
        : choice.model;
}

async function load(): Promise<void> {
    try {
        ai.value = await fetchAi();
        loadError.value = undefined;
    } catch (error: unknown) {
        loadError.value = errorMessage(error);
    }
}

/** `quiet`: no toast when it works (right after logging in, which has its own). */
async function check(quiet: boolean = false): Promise<void> {
    checking.value = true;
    try {
        ai.value = await checkAi();
        if (!ai.value.report?.problem && !quiet) {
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
    ai.value = found;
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
        ai.value = await logout();
        toast.add({ title: t("ai.loginFlow.loggedOut"), icon: "i-lucide-log-out" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        loggingOut.value = false;
    }
}

function changed(found: Ai): void {
    ai.value = found;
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
        id="ai"
        ref="section"
        class="grid scroll-mt-4 gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]"
        data-ai
    >
        <div class="flex flex-col gap-2">
            <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                <UIcon
                    :name="isFake ? 'i-lucide-flask-conical' : 'i-lucide-sparkles'"
                    class="size-4 text-muted"
                />
                {{ t("ai.title") }}
            </h2>
            <p v-if="ai" class="text-sm text-muted">{{ t(`ai.hint.${ai.provider}`) }}</p>
        </div>

        <div class="flex max-w-xl flex-col gap-5">
            <UAlert v-if="loadError" color="error" variant="subtle" :title="loadError" />

            <template v-if="ai">
                <UAlert
                    v-if="issue && issueText"
                    :color="issue.severity"
                    variant="subtle"
                    :icon="issue.severity === 'error' ? 'i-lucide-circle-alert' : 'i-lucide-clock'"
                    :title="issueText.title"
                    data-ai-alert
                >
                    <template #description>
                        <p v-if="issue.message" class="font-mono text-xs break-words">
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

                    <template v-if="!isFake && ai.available">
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

                        <dt class="text-muted">{{ t("ai.grading") }}</dt>
                        <dd class="break-words" data-grading-model>{{ model(ai.grading) }}</dd>

                        <dt class="text-muted">{{ t("ai.preparing") }}</dt>
                        <dd class="break-words">{{ model(ai.preparing) }}</dd>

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

                <template v-if="!isFake && ai.available">
                    <p
                        v-if="ai.credentials === 'token' && ai.models_from !== 'account'"
                        class="-mt-2 text-sm text-muted"
                        data-built-in-models
                    >
                        {{ t("ai.builtInModels") }}
                    </p>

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

                    <div
                        v-if="report && (report.five_hour || report.seven_day)"
                        class="flex flex-col gap-3"
                        data-usage
                    >
                        <UsageBar
                            v-if="report.five_hour"
                            :label="t('ai.fiveHours')"
                            :window="report.five_hour"
                        />
                        <UsageBar
                            v-if="report.seven_day"
                            :label="t('ai.sevenDays')"
                            :window="report.seven_day"
                        />
                        <p class="text-xs text-dimmed">
                            {{ t("ai.usageAsOf", { moment: format.moment(report.checked_at) }) }}
                            <template v-if="report.using_extra_usage">
                                {{ t("ai.extraUsage") }}
                            </template>
                        </p>
                    </div>

                    <div class="flex flex-wrap items-center gap-3">
                        <UButton
                            :label="t('ai.check')"
                            icon="i-lucide-plug-zap"
                            color="neutral"
                            variant="outline"
                            :loading="checking"
                            data-check-ai
                            @click="check()"
                        />
                        <span class="text-xs text-muted">{{ t("ai.checkHint") }}</span>
                    </div>
                </template>

                <FakeGraderOptions v-if="ai.fake" :fake="ai.fake" @changed="changed" />
            </template>
        </div>
    </section>
</template>
