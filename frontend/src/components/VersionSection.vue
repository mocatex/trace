<script setup lang="ts">
/** Settings → General → Version: what's new in this TRACE, and looking for newer versions. */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { checkForUpdates, saveUpdateCheck } from "@/api/updates";
import NewsModal from "@/components/NewsModal.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { useFormat } from "@/composables/useFormat";
import { useUpdates } from "@/composables/useUpdates";
import { errorMessage } from "@/i18n";

const { t } = useI18n();
const format = useFormat();
const overlay = useOverlay();
const toast = useToast();
const { updates, load } = useUpdates();
onMounted(load);

const checking = ref<boolean>(false);

/** "Up to date · checked 17:44", or that there is a newer version (the sidebar offers it). */
const checked = computed<string>(() => {
    const found = updates.value;
    if (!found?.checked_at) {
        return "";
    }
    const newest: string | undefined = found.newer[0]?.version;
    return newest
        ? t("updates.offerTitle", { version: newest })
        : `${t("updates.upToDate")} · ${t("updates.checked", { moment: format.moment(found.checked_at) })}`;
});

function failed(error: unknown): void {
    toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
}

async function setEnabled(enabled: boolean): Promise<void> {
    try {
        updates.value = await saveUpdateCheck(enabled);
    } catch (error: unknown) {
        failed(error);
    }
}

async function check(): Promise<void> {
    checking.value = true;
    try {
        updates.value = await checkForUpdates();
    } catch (error: unknown) {
        failed(error);
    } finally {
        checking.value = false;
    }
}

function showNews(): void {
    const versions = updates.value?.news ?? [];
    void overlay.create(NewsModal, { destroyOnClose: true }).open({ versions });
}
</script>

<template>
    <SettingsSection v-if="updates" :title="t('updates.title')" :info="t('updates.info')">
        <template #info>
            <span class="mt-2 block">
                {{ t("updates.license") }}
                <ULink
                    href="https://github.com/mocatex/trace"
                    target="_blank"
                    class="text-default underline"
                    data-source
                    >{{ t("updates.source") }}</ULink
                >
            </span>
        </template>
        <div class="flex flex-wrap items-center gap-x-3 gap-y-2" data-version>
            <span class="font-medium text-highlighted">TRACE {{ updates.version }}</span>
            <UButton
                :label="t('updates.news')"
                icon="i-lucide-sparkles"
                color="neutral"
                variant="outline"
                size="sm"
                data-show-news
                @click="showNews"
            />
        </div>
        <div v-if="updates.can_check" class="flex flex-wrap items-center gap-x-6 gap-y-2">
            <USwitch
                :model-value="updates.enabled"
                :label="t('updates.daily')"
                data-daily
                @update:model-value="setEnabled"
            />
            <div class="flex items-center gap-1 text-sm">
                <span v-if="updates.check_failed" class="text-warning" data-check-failed>
                    {{ t("updates.failed") }}
                </span>
                <span v-else-if="updates.checked_at" class="text-muted" data-checked>
                    {{ checked }}
                </span>
                <UButton
                    icon="i-lucide-refresh-cw"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :aria-label="t('updates.check')"
                    :title="t('updates.check')"
                    :loading="checking"
                    data-check-updates
                    @click="check"
                />
            </div>
        </div>
        <p v-else class="text-sm text-muted" data-from-code>{{ t("updates.fromCode") }}</p>
    </SettingsSection>
</template>
