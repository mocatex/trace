<script setup lang="ts">
/** Settings → General → Version: what's new in this TRACE, and looking for newer versions. */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";

import { checkForUpdates, saveUpdateCheck } from "@/api/updates";
import NewsModal from "@/components/NewsModal.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import UpdateModal from "@/components/UpdateModal.vue";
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
    const versions = updates.value?.history ?? [];
    void overlay.create(NewsModal, { destroyOnClose: true }).open({ versions });
}

function showUpdate(): void {
    if (updates.value) {
        void overlay.create(UpdateModal, { destroyOnClose: true }).open({ updates: updates.value });
    }
}
</script>

<template>
    <SettingsSection v-if="updates" :title="t('updates.title')" :info="t('updates.info')">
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
            <UButton
                v-if="updates.newer[0]"
                :label="t('updates.available', { version: updates.newer[0].version })"
                icon="i-lucide-circle-arrow-up"
                size="sm"
                data-show-update
                @click="showUpdate"
            />
        </div>
        <template v-if="updates.can_check">
            <USwitch
                :model-value="updates.enabled"
                :label="t('updates.daily')"
                data-daily
                @update:model-value="setEnabled"
            />
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <UButton
                    :label="t('updates.check')"
                    icon="i-lucide-refresh-cw"
                    color="neutral"
                    variant="outline"
                    size="sm"
                    :loading="checking"
                    data-check-updates
                    @click="check"
                />
                <span v-if="updates.check_failed" class="text-warning" data-check-failed>
                    {{ t("updates.failed") }}
                </span>
                <template v-else-if="updates.checked_at">
                    <span v-if="updates.newer.length === 0" class="text-success">
                        {{ t("updates.upToDate") }}
                    </span>
                    <span class="text-muted">
                        {{ t("updates.checked", { moment: format.moment(updates.checked_at) }) }}
                    </span>
                </template>
            </div>
        </template>
        <p v-else class="text-sm text-muted" data-from-code>{{ t("updates.fromCode") }}</p>
        <p class="text-sm text-muted">
            {{ t("updates.license") }}
            <ULink
                href="https://github.com/mocatex/trace"
                target="_blank"
                class="text-default underline"
                data-source
                >{{ t("updates.source") }}</ULink
            >
        </p>
    </SettingsSection>
</template>
