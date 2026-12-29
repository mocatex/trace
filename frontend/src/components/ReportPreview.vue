<script setup lang="ts">
/**
 * A student's report in a wide panel, exactly as the file will look. It runs in a frame of its
 * own that can't reach TRACE; ‹ and › go through the students.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { finalReportUrl } from "@/api/final";
import { reportUrl } from "@/api/reports";

const props = defineProps<{
    /** `released`: the report is out, shown as the student gets it. */
    reports: readonly { copyId: number; name: string; released: boolean }[];
    /** The final reports of a finished exam, not the first ones. */
    final?: boolean;
}>();
/** The copy whose report is shown; undefined: closed. */
const shown = defineModel<number | undefined>({ required: true });

const { t } = useI18n();

const index = computed<number>(() => props.reports.findIndex((r) => r.copyId === shown.value));
const url = computed<string>(() => {
    const id: number = shown.value ?? 0;
    return props.final ? finalReportUrl(id) : reportUrl(id);
});
const open = computed<boolean>({
    get: () => index.value >= 0,
    set: (value) => {
        if (!value) {
            shown.value = undefined;
        }
    },
});

function go(step: number): void {
    const next = props.reports[index.value + step];
    if (next) {
        shown.value = next.copyId;
    }
}
</script>

<template>
    <USlideover
        v-model:open="open"
        :title="reports[index]?.name ?? ''"
        :description="t(reports[index]?.released ? 'reports.releasedHint' : 'reports.previewHint')"
        :ui="{
            content: 'sm:max-w-4xl',
            body: 'p-0 sm:p-0 flex',
            wrapper: 'min-w-0 flex-1',
            close: 'static',
        }"
    >
        <template #actions>
            <div class="ms-6 me-1.5 flex shrink-0 items-center gap-1 border-e border-default pe-3">
                <UButton
                    v-if="shown !== undefined"
                    icon="i-lucide-external-link"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :label="t('reports.newTab')"
                    :to="url"
                    external
                    target="_blank"
                    class="me-3"
                    data-new-tab
                />
                <span class="me-2 text-sm text-muted tabular-nums">{{
                    t("results.position", { n: index + 1, of: reports.length })
                }}</span>
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index <= 0"
                    :aria-label="t('reports.previous')"
                    data-previous
                    @click="go(-1)"
                />
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index >= reports.length - 1"
                    :aria-label="t('reports.next')"
                    data-next
                    @click="go(1)"
                />
            </div>
        </template>
        <template #body>
            <iframe
                v-if="shown !== undefined"
                :key="shown"
                :src="url"
                :title="t('reports.previewOf', { name: reports[index]?.name ?? '' })"
                sandbox="allow-scripts allow-popups allow-downloads"
                class="w-full flex-1 border-0 bg-white"
            />
        </template>
    </USlideover>
</template>
