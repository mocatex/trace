<script setup lang="ts">
/** Settings → General: how TRACE looks, its language and how dates are written (all three are
 * remembered in this browser), where its data is, and its version. */
import type { RadioGroupItem } from "@nuxt/ui";
import { useColorMode } from "@vueuse/core";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type DataFolder } from "@/api/health";
import SettingsSection from "@/components/SettingsSection.vue";
import VersionSection from "@/components/VersionSection.vue";
import { useCopy } from "@/composables/useCopy";
import { dateStyle } from "@/composables/useFormat";
import { folderLink, moveLink, thisComputer } from "@/dataFolder";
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

const copy = useCopy();
/** `undefined` while it's loading, null if links to it aren't set up. */
const folder = ref<DataFolder | null>();
const devTools = ref<boolean>(false);
const computer: DataFolder["system"] = thisComputer();
/** With data-dev/ the start script would switch to the real exams. */
const devCommand: string =
    computer === "windows"
        ? "powershell -ExecutionPolicy Bypass -File launcher\\setup-link.ps1 data-dev"
        : "./launcher/setup-link.sh data-dev";
onMounted(async () => {
    const health = await fetchHealth();
    devTools.value = health?.dev_tools ?? false;
    folder.value = health?.data_folder ?? null;
});

/** Big selectable cards, all the same width. */
const CHOICE_UI = { item: "min-w-32 flex-1 sm:flex-none" } as const;
</script>

<template>
    <div class="divide-y divide-default rounded-xl border border-default bg-default">
        <SettingsSection :title="t('settings.appearance')">
            <URadioGroup
                v-model="colorMode"
                :items="appearances"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
        <SettingsSection :title="t('settings.language')" :info="t('settings.languageInfo')">
            <URadioGroup
                v-model="locale"
                :items="languages"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
        <SettingsSection :title="t('settings.dateFormat')" :info="t('settings.dateFormatInfo')">
            <URadioGroup
                v-model="dateStyle"
                :items="dateStyles"
                variant="card"
                orientation="horizontal"
                indicator="hidden"
                :ui="CHOICE_UI"
            />
        </SettingsSection>
        <SettingsSection
            v-if="folder !== undefined"
            :title="t('dataFolder.title')"
            :info="t('dataFolder.info')"
        >
            <div v-if="folder" class="flex flex-wrap items-center gap-2" data-folder>
                <code class="min-w-0 text-sm break-all">{{ folder.path }}</code>
                <UButton
                    icon="i-lucide-copy"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :aria-label="t('dataFolder.copy')"
                    :title="t('dataFolder.copy')"
                    @click="copy(folder.path, t('dataFolder.copied'))"
                />
                <UButton
                    icon="i-lucide-folder-open"
                    color="neutral"
                    variant="outline"
                    size="sm"
                    :href="folderLink(folder)"
                    external
                    :label="t('dataFolder.show', { app: t(`dataFolder.app.${folder.system}`) })"
                />
                <UTooltip v-if="folder.can_update" :text="t('dataFolder.moveHint')">
                    <UButton
                        icon="i-lucide-folder-input"
                        color="neutral"
                        variant="outline"
                        size="sm"
                        :href="moveLink(folder)"
                        external
                        :label="t('dataFolder.move')"
                        data-move-folder
                    />
                </UTooltip>
            </div>
            <div v-else class="flex flex-col gap-1.5 text-sm text-muted" data-folder-setup>
                <p>{{ t("dataFolder.setup") }}</p>
                <code v-if="devTools" class="text-default">{{ devCommand }}</code>
                <ol v-else class="list-decimal space-y-1 ps-5">
                    <li>{{ t("dataFolder.steps.open") }}</li>
                    <li>{{ t(`dataFolder.steps.${computer}`) }}</li>
                    <li>{{ t("dataFolder.steps.reload") }}</li>
                </ol>
            </div>
        </SettingsSection>
        <VersionSection />
    </div>
</template>
