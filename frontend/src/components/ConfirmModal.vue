<script setup lang="ts">
import { useI18n } from "vue-i18n";

/** A yes/no question; opened through `useConfirm`, which waits for the answer. */
defineProps<{
    title: string;
    description: string;
    items?: string[];
    confirmLabel: string;
    /** The "no" button; "Cancel" unless that would clash, e.g. when cancelling a job. */
    cancelLabel?: string;
}>();
const emit = defineEmits<{ close: [confirmed: boolean] }>();

const { t } = useI18n();
</script>

<template>
    <UModal
        :title="title"
        :description="items ? undefined : description"
        :close="{ onClick: () => emit('close', false) }"
    >
        <template v-if="items" #body>
            <ul class="list-disc space-y-1 ps-5">
                <li v-for="(item, index) in items" :key="index">{{ item }}</li>
            </ul>
            <p class="mt-4 text-sm text-muted">{{ description }}</p>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="cancelLabel ?? t('common.cancel')"
                    @click="emit('close', false)"
                />
                <UButton color="error" :label="confirmLabel" @click="emit('close', true)" />
            </div>
        </template>
    </UModal>
</template>
