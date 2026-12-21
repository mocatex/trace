<script setup lang="ts">
/** The switch above a list: its active items or its archived ones, each with their count. */
import type { TabsItem } from "@nuxt/ui";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { ListTab } from "@/composables/useArchivableList";

const props = defineProps<{ active?: number; archived?: number }>();
const tab = defineModel<ListTab>({ required: true });

const { t } = useI18n();

const items = computed<TabsItem[]>(() => [
    { label: t("common.active"), value: "active", badge: badge(props.active) },
    { label: t("common.archivedTab"), value: "archived", badge: badge(props.archived) },
]);

function badge(count: number | undefined): TabsItem["badge"] {
    return count === undefined
        ? undefined
        : { label: String(count), color: "neutral", variant: "soft", size: "sm" };
}

/** A segmented control: grey track, white "pill" under the chosen side. */
const SWITCH_UI = {
    root: "w-fit",
    list: "w-fit",
    indicator: "bg-default shadow-xs dark:bg-accented",
    trigger: "grow-0 px-3 data-[state=active]:text-highlighted",
} as const;
</script>

<template>
    <UTabs
        v-model="tab"
        :items="items"
        :content="false"
        variant="pill"
        color="neutral"
        size="sm"
        :ui="SWITCH_UI"
    />
</template>
