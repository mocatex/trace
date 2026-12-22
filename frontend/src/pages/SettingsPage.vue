<script setup lang="ts">
import type { RadioGroupItem } from "@nuxt/ui";
import { useColorMode } from "@vueuse/core";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import AppPage from "@/components/AppPage.vue";
import PageHeader from "@/components/PageHeader.vue";
import { dateStyle } from "@/composables/useFormat";
import { formatDate, todayIso, type DateStyle } from "@/format";

/** TRACE's settings. For now how it looks; grading settings follow in M8. */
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
        </div>
    </AppPage>
</template>
