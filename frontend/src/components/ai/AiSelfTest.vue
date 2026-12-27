<script setup lang="ts">
/**
 * Settings → AI → Self-test: does the provider (Claude Code) still work the way TRACE relies on?
 * The free checks reach no model; "Also test grading" adds three small paid calls. Each check
 * shows what it found or, if it failed, who can fix it. When only a TRACE update can, the
 * report (versions and check results; no names, account or student data) goes to GitHub.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    fetchAi,
    fetchSelfTest,
    startSelfTest,
    type Ai,
    type SelfTest,
    type SelfTestCheck,
} from "@/api/ai";
import SettingsSection from "@/components/SettingsSection.vue";
import { useFormat } from "@/composables/useFormat";
import { POLL_MS } from "@/composables/useJob";
import { errorMessage } from "@/i18n";
import { newIssueUrl } from "@/support";

const props = defineProps<{ ai: Ai }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const { t } = useI18n();
const toast = useToast();
const format = useFormat();

const test = ref<SelfTest | null>(null);
const withGrading = ref<boolean>(false);
const starting = ref<boolean>(false);
let timer: ReturnType<typeof setTimeout> | undefined;
let stopped = false;

const name = computed<string>(() => t(`ai.name.${props.ai.provider}`));
const running = computed<boolean>(() => !!test.value && !test.value.finished_at);
/** Once a test has ended, its passed checks fold away behind the summary unless opened. */
const showAll = ref<boolean>(false);
const passedCount = computed<number>(
    () => test.value?.checks.filter((check) => check.state === "passed").length ?? 0,
);
const shown = computed<SelfTestCheck[]>(() => {
    if (!test.value) {
        return [];
    }
    if (running.value || showAll.value) {
        return test.value.checks;
    }
    return test.value.checks.filter((check) => check.state !== "passed");
});
/** "All 9 checks passed", "7 of 9 checks passed"; none while it runs. */
const summary = computed<string | null>(() => {
    if (!test.value?.finished_at) {
        return null;
    }
    const total: number = test.value.checks.length;
    return test.value.passed
        ? t("ai.selfTest.allPassed", { total })
        : t("ai.selfTest.somePassed", { passed: passedCount.value, total });
});

/** "Last test: 27.12.2026, 14:02 · passed", from the stored outcome (also after a restart). */
const last = computed<string | null>(() => {
    const found = props.ai.last_self_test;
    if (!found || running.value) {
        return null;
    }
    return t("ai.selfTest.last", {
        moment: format.moment(found.at),
        outcome: t(found.passed ? "ai.selfTest.passed" : "ai.selfTest.failed"),
    });
});

const issueUrl = computed<string | null>(() =>
    test.value?.report
        ? newIssueUrl(
              t("ai.selfTest.issueTitle", { name: name.value, version: props.ai.version ?? "" }),
              test.value.report,
          )
        : null,
);

/** What a check found, or (failed) what fixes it. */
function detail(check: SelfTestCheck): string {
    if (check.state === "passed") {
        const values: Record<string, string> = { ...check.values };
        if (values.credentials) {
            values.credentials = t(`ai.credentials.${values.credentials}`);
        }
        return t(`ai.selfTest.found.${check.id}`, values);
    }
    if (check.state !== "failed" || !check.remedy) {
        return "";
    }
    if (check.remedy === "wait" && check.resume_at) {
        return t("ai.selfTest.remedy.waitUntil", { time: format.moment(check.resume_at) });
    }
    return t(`ai.selfTest.remedy.${check.remedy}`);
}

const ICONS: Record<SelfTestCheck["state"], string> = {
    waiting: "i-lucide-circle-dashed",
    running: "i-lucide-loader-circle",
    passed: "i-lucide-circle-check",
    failed: "i-lucide-circle-x",
};
const COLORS: Record<SelfTestCheck["state"], string> = {
    waiting: "text-dimmed",
    running: "text-muted animate-spin",
    passed: "text-success",
    failed: "text-error",
};

async function poll(): Promise<void> {
    clearTimeout(timer);
    try {
        const found: SelfTest | null = await fetchSelfTest();
        const ended: boolean = running.value && !!found?.finished_at;
        test.value = found;
        if (ended) {
            emit("changed", await fetchAi()); // its outcome and what its calls reported
        }
    } catch {
        // Backend briefly unreachable (e.g. restarting): keep trying while one runs.
    }
    if (running.value && !stopped) {
        timer = setTimeout(() => void poll(), POLL_MS);
    }
}

async function start(): Promise<void> {
    starting.value = true;
    try {
        test.value = await startSelfTest(withGrading.value);
        showAll.value = false;
        void poll();
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        starting.value = false;
    }
}

async function copyReport(): Promise<void> {
    if (!test.value?.report) {
        return;
    }
    try {
        await navigator.clipboard.writeText(test.value.report);
        toast.add({ title: t("ai.selfTest.copied"), color: "success", icon: "i-lucide-copy" });
    } catch {
        toast.add({
            title: t("ai.selfTest.copyFailed"),
            color: "error",
            icon: "i-lucide-circle-alert",
        });
    }
}

onMounted(() => void poll());
onBeforeUnmount(() => {
    stopped = true;
    clearTimeout(timer);
});
</script>

<template>
    <SettingsSection
        :title="t('ai.selfTest.title')"
        :info="t('ai.selfTest.info', { name })"
        icon="i-lucide-stethoscope"
        data-self-test
    >
        <template #aside>
            <p v-if="last" class="text-xs text-muted" data-last-self-test>{{ last }}</p>
        </template>

        <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
            <UButton
                :label="t('ai.selfTest.run', { name })"
                icon="i-lucide-play"
                color="neutral"
                variant="outline"
                :loading="starting || running"
                :disabled="starting || running"
                data-run-self-test
                @click="start"
            />
            <UCheckbox
                v-model="withGrading"
                :label="t('ai.selfTest.withGrading')"
                :description="t('ai.selfTest.withGradingHint')"
                :disabled="running"
                data-with-grading
            />
        </div>

        <div v-if="summary" class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span
                class="flex items-center gap-1.5"
                :class="test?.passed ? 'text-success' : 'text-error'"
                data-summary
                :data-all-passed="test?.passed ? '' : undefined"
            >
                <UIcon
                    :name="test?.passed ? 'i-lucide-circle-check' : 'i-lucide-circle-x'"
                    class="size-4"
                />
                {{ summary }}
            </span>
            <UButton
                v-if="passedCount > 0"
                :label="t(showAll ? 'ai.selfTest.hidePassed' : 'ai.selfTest.showAll')"
                :trailing-icon="showAll ? 'i-lucide-chevron-up' : 'i-lucide-chevron-down'"
                color="neutral"
                variant="link"
                size="xs"
                class="p-0"
                data-toggle-checks
                @click="showAll = !showAll"
            />
        </div>

        <ul v-if="shown.length" class="flex flex-col gap-1.5 text-sm" data-checks>
            <li
                v-for="check in shown"
                :key="check.id"
                class="grid grid-cols-[1rem_minmax(0,11rem)_minmax(0,1fr)] items-center gap-x-2"
                :data-check="check.id"
                :data-state="check.state"
            >
                <UIcon :name="ICONS[check.state]" class="size-4" :class="COLORS[check.state]" />
                <span
                    class="truncate"
                    :class="check.state === 'waiting' ? 'text-muted' : 'text-default'"
                >
                    {{ t(`ai.selfTest.checks.${check.id}`) }}
                </span>
                <span class="text-xs text-muted" data-detail>{{ detail(check) }}</span>
                <p
                    v-if="check.state === 'failed' && check.problem"
                    class="col-start-3 line-clamp-2 font-mono text-xs break-words text-dimmed"
                    :title="check.problem"
                    data-problem
                >
                    {{ check.problem }}
                </p>
            </li>
        </ul>

        <UAlert
            v-if="test?.needs_update && test.report"
            color="error"
            variant="subtle"
            icon="i-lucide-wrench"
            :title="t('ai.selfTest.update.title')"
            :description="t('ai.selfTest.update.text', { name })"
            data-needs-update
        >
            <template #actions>
                <UButton
                    :label="t('ai.selfTest.update.report')"
                    icon="i-lucide-github"
                    color="error"
                    size="sm"
                    :to="issueUrl ?? undefined"
                    target="_blank"
                    data-report-issue
                />
                <UButton
                    :label="t('ai.selfTest.update.copy')"
                    icon="i-lucide-copy"
                    color="neutral"
                    variant="outline"
                    size="sm"
                    data-copy-report
                    @click="copyReport"
                />
            </template>
        </UAlert>
    </SettingsSection>
</template>
