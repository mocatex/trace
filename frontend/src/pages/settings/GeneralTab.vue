<script setup lang="ts">
/** Settings → General: how TRACE looks, its language and how dates are written. All three are
 * remembered in this browser. */
import type { RadioGroupItem } from "@nuxt/ui";
import { useColorMode } from "@vueuse/core";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import SettingsSection from "@/components/SettingsSection.vue";
import { dateStyle } from "@/composables/useFormat";
import { formatDate, todayIso, type DateStyle } from "@/format";

const { t, locale } = useI18n();

/** Light, dark or like the computer ("auto"), as Nuxt UI keeps it. */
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
    <div class="divide-y divide-default rounded-xl border border-default bg-default">
        <SettingsSection :title="t('settings.appearance')" :hint="t('settings.appearanceHint')">
            <URadioGroup
                v-model="colorMode"
                :items="appearances"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
        <SettingsSection :title="t('settings.language')" :hint="t('settings.languageHint')">
            <URadioGroup
                v-model="locale"
                :items="languages"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
        <SettingsSection :title="t('settings.dateFormat')" :hint="t('settings.dateFormatHint')">
            <URadioGroup
                v-model="dateStyle"
                :items="dateStyles"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
    </div>
</template>
