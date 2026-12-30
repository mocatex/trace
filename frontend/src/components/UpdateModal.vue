<script setup lang="ts">
/**
 * A newer version: what's new, and "Update now". The update runs on the computer, in a window of
 * its own (launcher/update.sh); this dialog waits for the new TRACE and then reloads the page.
 */
import { useIntervalFn } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { fetchHealth, type DataFolder } from "@/api/health";
import { requestUpdate, type Updates } from "@/api/updates";
import { openLink, reloadPage } from "@/browser";
import VersionNotes from "@/components/VersionNotes.vue";
import { updateLink } from "@/dataFolder";
import { errorMessage } from "@/i18n";

const props = defineProps<{ updates: Updates }>();
const emit = defineEmits<{ close: [] }>();

const { t } = useI18n();

const newest = computed<string>(() => props.updates.newer[0]?.version ?? "");
const starting = ref<boolean>(false);
const running = ref<boolean>(false);
const problem = ref<string>();

const waiting = useIntervalFn(() => void reloadWhenDone(), 2000, { immediate: false });

async function reloadWhenDone(): Promise<void> {
    // Not reachable while it restarts: null.
    const version: string | undefined = (await fetchHealth())?.version;
    if (version !== undefined && version !== props.updates.version) {
        waiting.pause();
        reloadPage();
    }
}

async function start(): Promise<void> {
    starting.value = true;
    problem.value = undefined;
    try {
        const folder: DataFolder | null = (await fetchHealth())?.data_folder ?? null;
        await requestUpdate();
        if (folder) {
            openLink(updateLink(folder));
        }
        running.value = true;
        waiting.resume();
    } catch (error: unknown) {
        problem.value = errorMessage(error);
    } finally {
        starting.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t(running ? 'updates.runningTitle' : 'updates.offerTitle', { version: newest })"
        :description="running ? undefined : t('updates.offerText', { current: updates.version })"
        :close="{ onClick: () => emit('close') }"
        scrollable
        :ui="{ content: running ? undefined : 'sm:max-w-3xl', footer: 'justify-end' }"
    >
        <template #body>
            <div v-if="running" class="flex flex-col gap-4" role="status" data-updating>
                <UProgress size="sm" />
                <p>{{ t("updates.running") }}</p>
                <p class="text-sm text-muted">
                    {{ t("updates.noWindow") }}
                    <UButton
                        :label="t('updates.again')"
                        variant="link"
                        class="p-0"
                        data-update-again
                        @click="start"
                    />.
                </p>
            </div>
            <VersionNotes
                v-else
                :versions="updates.newer"
                :empty="t('updates.newsEmpty')"
                data-update-notes
            />
            <UAlert
                v-if="problem"
                color="warning"
                variant="subtle"
                icon="i-lucide-circle-alert"
                :title="problem"
                class="mt-4"
                data-update-problem
            />
            <p v-if="!updates.can_update" class="mt-4 text-sm text-muted" data-update-by-hand>
                {{ t("updates.byHand") }}
            </p>
        </template>
        <template v-if="!running" #footer>
            <UButton
                color="neutral"
                variant="ghost"
                :label="t('updates.later')"
                @click="emit('close')"
            />
            <UButton
                v-if="updates.can_update"
                icon="i-lucide-download"
                :label="t('updates.now')"
                :loading="starting"
                data-update-now
                @click="start"
            />
        </template>
    </UModal>
</template>
