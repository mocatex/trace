<script setup lang="ts">
import { useI18n } from "vue-i18n";

/** A yes/no question; opened through `useConfirm`, which waits for the answer. */
defineProps<{
    title: string;
    description: string;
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
        :description="description"
        :close="{ onClick: () => emit('close', false) }"
    >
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
