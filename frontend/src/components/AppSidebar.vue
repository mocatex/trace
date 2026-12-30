<script setup lang="ts">
import { useI18n } from "vue-i18n";

import ApiStatus from "@/components/ApiStatus.vue";
import OpenFolderLink from "@/components/OpenFolderLink.vue";
import RunIndicator from "@/components/RunIndicator.vue";
import SidebarLink from "@/components/SidebarLink.vue";
import UpdateNotice from "@/components/UpdateNotice.vue";

const { t } = useI18n();

/** No border: the sidebar sits on the grey window background, next to the page card. */
const SIDEBAR_UI = {
    root: "flex border-e-0",
    header: "h-auto px-4 pt-5 pb-4",
    body: "gap-0.5 px-3 py-0",
    footer: "flex-col items-stretch gap-0.5 px-3 pt-2 pb-3",
} as const;
</script>

<template>
    <UDashboardSidebar :default-size="15" :min-size="15" :max-size="15" :ui="SIDEBAR_UI">
        <template #header>
            <RouterLink to="/" class="flex items-center gap-3 rounded-lg">
                <span
                    class="flex size-9 items-center justify-center rounded-xl bg-linear-to-br from-emerald-400 to-emerald-600 text-white shadow-sm"
                    aria-hidden="true"
                >
                    <UIcon name="i-lucide-check-check" class="size-5" />
                </span>
                <span class="flex flex-col leading-tight">
                    <span class="font-semibold tracking-tight text-highlighted">TRACE</span>
                    <span class="text-xs text-muted">{{ t("brand.tagline") }}</span>
                </span>
            </RouterLink>
        </template>

        <nav class="flex flex-col gap-0.5" :aria-label="t('nav.main')">
            <SidebarLink kind="class" to="/classes" :label="t('nav.classes')" />
            <SidebarLink kind="module" to="/modules" :label="t('nav.modules')" />
            <SidebarLink kind="course" to="/courses" :label="t('nav.courses')" />
            <SidebarLink kind="exam" to="/exams" :also="['/exercises']" :label="t('nav.exams')" />
        </nav>

        <template #footer>
            <RunIndicator />
            <nav class="flex flex-col gap-0.5" :aria-label="t('nav.more')">
                <SidebarLink kind="settings" to="/settings" :label="t('nav.settings')" />
                <SidebarLink kind="trash" to="/trash" :label="t('nav.trash')" />
                <OpenFolderLink />
            </nav>
            <USeparator class="my-2" />
            <UpdateNotice />
            <ApiStatus />
        </template>
    </UDashboardSidebar>
</template>
