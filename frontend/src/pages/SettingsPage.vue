<script setup lang="ts">
import type { RadioGroupItem } from "@nuxt/ui";
import { useColorMode, watchDebounced } from "@vueuse/core";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamSettings } from "@/api/exams";
import { fetchExamDefaults, saveExamDefaults } from "@/api/settings";
import AppPage from "@/components/AppPage.vue";
import ExamGradingFields from "@/components/ExamGradingFields.vue";
import PageHeader from "@/components/PageHeader.vue";
import { dateStyle } from "@/composables/useFormat";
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
        </div>
    </AppPage>
</template>
