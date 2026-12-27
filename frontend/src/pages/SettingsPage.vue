<script setup lang="ts">
import type { RadioGroupItem } from "@nuxt/ui";
import { useToast } from "@nuxt/ui/composables";
import { useColorMode, watchDebounced } from "@vueuse/core";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSettings } from "@/api/exams";
import { fetchHealth } from "@/api/health";
import { fetchActiveJobs, startDemoJob, type Job } from "@/api/jobs";
import {
    fetchExamDefaults,
    fetchFakeGrader,
    hitUsageLimit,
    saveExamDefaults,
    saveFakeGrader,
    type FakeGrader,
    type FakeGraderInput,
} from "@/api/settings";
import AppPage from "@/components/AppPage.vue";
import ClaudeCodeSection from "@/components/ClaudeCodeSection.vue";
import ExamGradingFields from "@/components/ExamGradingFields.vue";
import JobProgress from "@/components/JobProgress.vue";
import PageHeader from "@/components/PageHeader.vue";
import { dateStyle, useFormat } from "@/composables/useFormat";
import { formatDate, todayIso, type DateStyle } from "@/format";
import { errorMessage } from "@/i18n";

/** TRACE's settings: how it looks, and what new exams start with. Grading settings follow
 * in M8; then the page gets tidied up into groups. */
const { t, locale } = useI18n();

/** Light, dark or like the computer ("auto"); remembered in this browser, as Nuxt UI does. */
const { store: colorMode } = useColorMode();

const appearances = computed<RadioGroupItem[]>(() => [
    { value: "auto", label: t("settings.system"), icon: "i-lucide-monitor" },
    { value: "light", label: t("settings.light"), icon: "i-lucide-sun" },
    { value: "dark", label: t("settings.dark"), icon: "i-lucide-moon" },
]);

/** Each language in its own name, so it can be found whichever language is on. */
const languages: RadioGroupItem[] = [
    { value: "en", label: "English" },
    { value: "de", label: "Deutsch" },
];

/** Each date style shown as today's date in it, in the interface language. */
const dateStyles = computed<RadioGroupItem[]>(() =>
    (["numeric", "monthName"] satisfies DateStyle[]).map((style) => ({
        value: style,
        label: formatDate(todayIso(), style, locale.value),
    })),
);

/** "Defaults for new exams", stored in TRACE (not the browser), saved on every change. */
const defaults = ref<ExamSettings>();
const defaultsState = ref<"idle" | "saving" | "saved">("idle");
const defaultsError = ref<string>();

onMounted(async () => {
    try {
        defaults.value = await fetchExamDefaults();
    } catch (caught: unknown) {
        defaultsError.value = errorMessage(caught);
    }
});

watchDebounced(
    defaults,
    async (value, previous) => {
        if (!value || !previous) {
            return; // the first load is no change
        }
        defaultsState.value = "saving";
        try {
            await saveExamDefaults(value);
            defaultsState.value = "saved";
            defaultsError.value = undefined;
        } catch (caught: unknown) {
            defaultsState.value = "idle";
            defaultsError.value = errorMessage(caught);
        }
    },
    { debounce: 400 },
);

/** "Fake grader", only while TRACE runs with it: how it behaves, saved on every change and
 * read at its next answer, so a running run can be watched pausing, flagging, retrying. */
const format = useFormat();
const fake = ref<FakeGraderInput>();
const fakeState = ref<"idle" | "saving" | "saved">("idle");
const fakeError = ref<string>();
const limitUntil = ref<string | null>(null);

function showFake(found: FakeGrader): void {
    limitUntil.value = found.usage_limit_until;
}

onMounted(async () => {
    if ((await fetchHealth())?.grader_backend !== "fake") {
        return;
    }
    try {
        const found: FakeGrader = await fetchFakeGrader();
        fake.value = {
            delay_seconds: found.delay_seconds,
            flag_percent: found.flag_percent,
            invalid_percent: found.invalid_percent,
        };
        showFake(found);
    } catch (caught: unknown) {
        fakeError.value = errorMessage(caught);
    }
});

watchDebounced(
    fake,
    async (value, previous) => {
        if (!value || !previous) {
            return; // the first load is no change
        }
        fakeState.value = "saving";
        try {
            showFake(await saveFakeGrader(value));
            fakeState.value = "saved";
            fakeError.value = undefined;
        } catch (caught: unknown) {
            fakeState.value = "idle";
            fakeError.value = errorMessage(caught);
        }
    },
    { debounce: 400, deep: true },
);

async function hitLimit(): Promise<void> {
    try {
        showFake(await hitUsageLimit());
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-alert" });
    }
}

/** Developer tools (only with data-dev/): a demo job, to try pause, resume and cancel. */
const devTools = ref<boolean>(false);
const demoJobId = ref<number>();
const DEMO_COUNT = 30;
const toast = useToast();

onMounted(async () => {
    devTools.value = (await fetchHealth())?.dev_tools ?? false;
    if (devTools.value) {
        const active: Job[] = await fetchActiveJobs();
        demoJobId.value = active.find((job) => job.type === "demo")?.id; // after a reload
    }
});

function inMinutes(minutes: number): string {
    return new Date(Date.now() + minutes * 60_000).toISOString();
}

/** Now, or in 1 minute with an end time 1 minute later (to see both happen). */
async function startDemo(scheduled: boolean): Promise<void> {
    try {
        const job: Job = await startDemoJob({
            count: DEMO_COUNT,
            seconds: 1,
            start_at: scheduled ? inMinutes(1) : null,
            end_at: scheduled ? inMinutes(2) : null,
        });
        demoJobId.value = job.id;
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-alert" });
    }
}

/** Big selectable cards, all the same width. */
const CHOICE_UI = { item: "min-w-32 flex-1 sm:flex-none" } as const;
</script>

<template>
    <AppPage>
        <PageHeader kind="settings" :title="t('nav.settings')" :subtitle="t('settings.subtitle')" />

        <div class="divide-y divide-default rounded-xl border border-default bg-default">
            <section class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]">
                <div>
                    <h2 class="font-semibold text-highlighted">{{ t("settings.appearance") }}</h2>
                    <p class="text-sm text-muted">{{ t("settings.appearanceHint") }}</p>
                </div>
                <URadioGroup
                    v-model="colorMode"
                    :items="appearances"
                    variant="card"
                    orientation="horizontal"
                    indicator="hidden"
                    :ui="CHOICE_UI"
                />
            </section>
            <section class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]">
                <div>
                    <h2 class="font-semibold text-highlighted">{{ t("settings.language") }}</h2>
                    <p class="text-sm text-muted">{{ t("settings.languageHint") }}</p>
                </div>
                <URadioGroup
                    v-model="locale"
                    :items="languages"
                    variant="card"
                    orientation="horizontal"
                    indicator="hidden"
                    :ui="CHOICE_UI"
                />
            </section>
            <section class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]">
                <div>
                    <h2 class="font-semibold text-highlighted">{{ t("settings.dateFormat") }}</h2>
                    <p class="text-sm text-muted">{{ t("settings.dateFormatHint") }}</p>
                </div>
                <URadioGroup
                    v-model="dateStyle"
                    :items="dateStyles"
                    variant="card"
                    orientation="horizontal"
                    indicator="hidden"
                    :ui="CHOICE_UI"
                />
            </section>
            <!-- Above the exam defaults, which load later: the sidebar's link scrolls here. -->
            <ClaudeCodeSection />
            <section class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]">
                <div class="flex flex-col gap-2">
                    <h2 class="font-semibold text-highlighted">{{ t("settings.examDefaults") }}</h2>
                    <p class="text-sm text-muted">{{ t("settings.examDefaultsHint") }}</p>
                    <p
                        v-if="defaultsState === 'saved'"
                        class="flex items-center gap-1 text-sm text-success"
                    >
                        <UIcon name="i-lucide-check" class="size-4" />
                        {{ t("settings.savedNote") }}
                    </p>
                </div>
                <div class="flex max-w-xl flex-col gap-4">
                    <UAlert
                        v-if="defaultsError"
                        color="error"
                        variant="subtle"
                        :title="defaultsError"
                    />
                    <ExamGradingFields v-if="defaults" v-model="defaults" />
                </div>
            </section>
            <section
                v-if="fake"
                class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]"
                data-fake-grader
            >
                <div class="flex flex-col gap-2">
                    <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                        <UIcon name="i-lucide-flask-conical" class="size-4 text-muted" />
                        {{ t("settings.fake.title") }}
                    </h2>
                    <p class="text-sm text-muted">{{ t("settings.fake.hint") }}</p>
                    <p
                        v-if="fakeState === 'saved'"
                        class="flex items-center gap-1 text-sm text-success"
                    >
                        <UIcon name="i-lucide-check" class="size-4" />
                        {{ t("settings.fake.saved") }}
                    </p>
                </div>
                <div class="flex max-w-xl flex-col gap-4">
                    <UAlert v-if="fakeError" color="error" variant="subtle" :title="fakeError" />
                    <div class="grid gap-4 sm:grid-cols-3">
                        <UFormField :label="t('settings.fake.delay')">
                            <UInputNumber
                                v-model="fake.delay_seconds"
                                :min="0"
                                :max="30"
                                :step="0.5"
                                data-fake-delay
                            />
                        </UFormField>
                        <UFormField :label="t('settings.fake.flags')">
                            <UInputNumber
                                v-model="fake.flag_percent"
                                :min="0"
                                :max="100"
                                :step="5"
                                data-fake-flags
                            />
                        </UFormField>
                        <UFormField :label="t('settings.fake.broken')">
                            <UInputNumber
                                v-model="fake.invalid_percent"
                                :min="0"
                                :max="100"
                                :step="5"
                                data-fake-broken
                            />
                        </UFormField>
                    </div>
                    <div class="flex flex-col gap-1">
                        <div>
                            <UButton
                                :label="t('settings.fake.hitLimit')"
                                icon="i-lucide-gauge"
                                color="warning"
                                variant="outline"
                                data-hit-limit
                                @click="hitLimit"
                            />
                        </div>
                        <p class="text-sm text-muted" data-limit-note>
                            {{
                                limitUntil && new Date(limitUntil) > new Date()
                                    ? t("settings.fake.limitUntil", {
                                          time: format.moment(limitUntil),
                                      })
                                    : t("settings.fake.hitLimitHint")
                            }}
                        </p>
                    </div>
                </div>
            </section>
            <section v-if="devTools" class="grid gap-4 p-6 md:grid-cols-[minmax(0,20rem)_1fr]">
                <div>
                    <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                        <UIcon name="i-lucide-wrench" class="size-4 text-muted" />
                        {{ t("settings.devTools") }}
                    </h2>
                    <p class="text-sm text-muted">{{ t("settings.devToolsHint") }}</p>
                </div>
                <div class="flex max-w-xl flex-col gap-4">
                    <div class="flex flex-col gap-1">
                        <div class="flex flex-wrap gap-2">
                            <UButton
                                :label="t('settings.demoNow')"
                                icon="i-lucide-play"
                                @click="startDemo(false)"
                            />
                            <UButton
                                :label="t('settings.demoScheduled')"
                                icon="i-lucide-calendar-clock"
                                color="neutral"
                                variant="outline"
                                @click="startDemo(true)"
                            />
                        </div>
                        <p class="text-sm text-muted">{{ t("settings.demoScheduledHint") }}</p>
                    </div>
                    <JobProgress
                        v-if="demoJobId !== undefined"
                        :key="demoJobId"
                        :job-id="demoJobId"
                        :title="t('settings.demoTitle', { count: DEMO_COUNT })"
                    />
                </div>
            </section>
        </div>
    </AppPage>
</template>
