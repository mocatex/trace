<script setup lang="ts">
/**
 * Logging Claude Code in from TRACE's page (Settings → AI provider): TRACE starts Claude Code's
 * own login, the teacher opens its link on claude.ai, allows access and pastes the code
 * claude.ai shows. The login then wins over a token in .env. An attempt survives a reload
 * (`ai.login`) and runs out after 10 minutes.
 */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { cancelLogin, finishLogin, startLogin, type Ai } from "@/api/ai";
import { ApiError } from "@/api/errors";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ ai: Ai }>();
/** `loggedIn` instead of `changed` once logged in: the section then hides this part. */
const emit = defineEmits<{ changed: [ai: Ai]; loggedIn: [ai: Ai] }>();

const { t } = useI18n();
const format = useFormat();

const code = ref<string>("");
const busy = ref<"start" | "finish" | "cancel">();
/** Why the last step failed, in Claude Code's words when it said why. */
const failure = ref<{ title: string; detail: string | null }>();

function failed(caught: unknown): void {
    const said: string | null =
        caught instanceof ApiError && caught.code === "login_failed" ? caught.message : null;
    failure.value = {
        title: said ? t("ai.loginFlow.failed") : errorMessage(caught),
        detail: said,
    };
}

/** The new state, or undefined if it failed (shown above the panel). */
async function run(
    step: "start" | "finish" | "cancel",
    call: () => Promise<Ai>,
): Promise<Ai | undefined> {
    busy.value = step;
    try {
        return await call();
    } catch (caught: unknown) {
        failed(caught);
        return undefined;
    } finally {
        busy.value = undefined;
    }
}

async function start(): Promise<void> {
    failure.value = undefined;
    code.value = "";
    const found: Ai | undefined = await run("start", startLogin);
    if (found) {
        emit("changed", found);
    }
}

async function finish(): Promise<void> {
    if (code.value.trim() === "" || busy.value) {
        return;
    }
    failure.value = undefined;
    const found: Ai | undefined = await run("finish", () => finishLogin(code.value));
    if (found) {
        code.value = "";
        emit("loggedIn", found);
    } else {
        // Claude Code ends the attempt after a refused code: the next try needs a new link.
        emit("changed", { ...props.ai, login: null });
    }
}

async function cancel(): Promise<void> {
    failure.value = undefined;
    const found: Ai | undefined = await run("cancel", cancelLogin);
    if (found) {
        emit("changed", found);
    }
}
</script>

<template>
    <div class="flex flex-col gap-3" data-claude-login>
        <UAlert
            v-if="failure"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="failure.title"
            data-login-failed
        >
            <template v-if="failure.detail" #description>
                <p class="font-mono text-xs break-words">{{ failure.detail }}</p>
            </template>
        </UAlert>

        <form
            v-if="ai.login"
            class="flex flex-col gap-4 rounded-lg border border-default p-4"
            data-login-panel
            @submit.prevent="finish"
        >
            <div class="flex flex-col gap-2">
                <p class="flex gap-2 text-sm">
                    <span class="font-semibold text-highlighted tabular-nums">1.</span>
                    {{ t("ai.loginFlow.step1") }}
                </p>
                <div class="pl-5">
                    <UButton
                        :to="ai.login.url"
                        target="_blank"
                        rel="noopener noreferrer"
                        :label="t('ai.loginFlow.open')"
                        trailing-icon="i-lucide-external-link"
                        data-login-link
                    />
                </div>
            </div>
            <div class="flex flex-col gap-2">
                <p class="flex gap-2 text-sm">
                    <span class="font-semibold text-highlighted tabular-nums">2.</span>
                    {{ t("ai.loginFlow.step2") }}
                </p>
                <div class="flex flex-wrap gap-2 pl-5">
                    <UInput
                        v-model="code"
                        :placeholder="t('ai.loginFlow.code')"
                        :aria-label="t('ai.loginFlow.code')"
                        autocomplete="off"
                        spellcheck="false"
                        class="min-w-0 flex-1 basis-56"
                        :ui="{ base: 'font-mono' }"
                        data-login-code
                    />
                    <UButton
                        type="submit"
                        :label="t('ai.loginFlow.submit')"
                        icon="i-lucide-log-in"
                        :loading="busy === 'finish'"
                        :disabled="code.trim() === ''"
                        data-login-submit
                    />
                </div>
            </div>
            <div class="flex flex-wrap items-center justify-between gap-2 pl-5">
                <span class="text-xs text-muted">
                    {{ t("ai.loginFlow.validUntil", { time: format.moment(ai.login.expires_at) }) }}
                </span>
                <UButton
                    :label="t('ai.loginFlow.cancel')"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :loading="busy === 'cancel'"
                    data-login-cancel
                    @click="cancel"
                />
            </div>
        </form>

        <div v-else>
            <UButton
                :label="failure ? t('ai.loginFlow.startAgain') : t('ai.loginFlow.logIn')"
                icon="i-lucide-log-in"
                :color="ai.credentials === 'none' ? 'primary' : 'neutral'"
                :variant="ai.credentials === 'none' ? 'solid' : 'outline'"
                :loading="busy === 'start'"
                data-log-in
                @click="start"
            />
        </div>
    </div>
</template>
