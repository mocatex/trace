<script setup lang="ts">
/** In the sidebar: a newer version of TRACE, if there is one. After an update it says once that
 *  it worked, with what's new. */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useIntervalFn, useLocalStorage } from "@vueuse/core";
import { computed, onMounted } from "vue";
import { useI18n } from "vue-i18n";

import NewsModal from "@/components/NewsModal.vue";
import UpdateModal from "@/components/UpdateModal.vue";
import { useUpdates } from "@/composables/useUpdates";

const { t } = useI18n();
const overlay = useOverlay();
const toast = useToast();
const { updates, load } = useUpdates();
useIntervalFn(() => void load(), 3_600_000); // TRACE itself asks GitHub only once a day

const newest = computed<string | undefined>(() => updates.value?.newer[0]?.version);

/** The version this browser saw last; empty on the first visit. */
const seen = useLocalStorage<string>("trace-version", "");
onMounted(async () => {
    await load();
    const version: string | undefined = updates.value?.version;
    if (version === undefined || version === seen.value) {
        return;
    }
    const updated: boolean = seen.value !== "";
    seen.value = version;
    if (updated) {
        toast.add({
            title: t("updates.done", { version }),
            color: "success",
            icon: "i-lucide-circle-check",
            duration: 15_000,
            actions: [{ label: t("updates.news"), onClick: showNews }],
        });
    }
});

function showNews(): void {
    // Only of this version: the ones before are under Settings.
    const versions = updates.value?.history.slice(0, 1) ?? [];
    void overlay.create(NewsModal, { destroyOnClose: true }).open({ versions });
}

function showUpdate(): void {
    if (updates.value) {
        void overlay.create(UpdateModal, { destroyOnClose: true }).open({ updates: updates.value });
    }
}
</script>

<template>
    <button
        v-if="newest"
        type="button"
        class="mb-1 flex cursor-pointer items-center gap-2.5 rounded-lg bg-primary/10 px-2.5 py-1.5 text-start text-sm font-medium text-primary transition-colors hover:bg-primary/20 focus-visible:outline-2 focus-visible:outline-primary"
        :title="t('updates.availableHint')"
        data-update
        @click="showUpdate"
    >
        <UIcon name="i-lucide-circle-arrow-up" class="size-5 shrink-0" />
        {{ t("updates.available", { version: newest }) }}
    </button>
</template>
