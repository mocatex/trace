<script setup lang="ts">
/**
 * TRACE's settings, in tabs with their own address (/settings/ai, …), so a link can open one
 * and a reload stays on it: General (looks, language, dates) · AI (provider, login, models,
 * usage) · New exams (defaults) · Developer (only with data-dev/).
 */
import type { TabsItem } from "@nuxt/ui";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";

import { fetchHealth } from "@/api/health";
import AppPage from "@/components/AppPage.vue";
import PageHeader from "@/components/PageHeader.vue";
import { SETTINGS_TABS, type SettingsTab } from "@/pages/settings/tabs";

const { t } = useI18n();
const route = useRoute();
const router = useRouter();

/** Developer tools exist only while TRACE runs on data-dev/. */
const devTools = ref<boolean>(false);

const ICONS: Record<SettingsTab, string> = {
    general: "i-lucide-sliders-horizontal",
    ai: "i-lucide-sparkles",
    exams: "i-lucide-file-text",
    developer: "i-lucide-wrench",
};

const items = computed<TabsItem[]>(() =>
    SETTINGS_TABS.filter((tab) => tab !== "developer" || devTools.value).map((tab) => ({
        value: tab,
        label: t(`settings.tabs.${tab}`),
        icon: ICONS[tab],
    })),
);

const tab = computed<string>({
    get: () => route.path.split("/")[2] ?? "general",
    set: (value: string) => void router.push(`/settings/${value}`),
});

onMounted(async () => {
    devTools.value = (await fetchHealth())?.dev_tools ?? false;
    leaveHiddenTab();
});

/** /settings/developer without data-dev/ (e.g. an old bookmark) shows General instead. */
function leaveHiddenTab(): void {
    if (route.path === "/settings/developer" && !devTools.value) {
        void router.replace("/settings/general");
    }
}
</script>

<template>
    <AppPage>
        <PageHeader kind="settings" :title="t('nav.settings')" :subtitle="t('settings.subtitle')" />
        <UTabs v-model="tab" :items="items" :content="false" variant="link" data-settings-tabs />
        <RouterView />
    </AppPage>
</template>
