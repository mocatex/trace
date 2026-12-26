<script setup lang="ts">
/** "Confirm pseudonymization": what goes to the AI from now on and what stays on this computer,
 * before the exam moves on to grading. Opened through `useOverlay`; closes with the answer. */
import { useI18n } from "vue-i18n";

/** How a pseudonym looks: 8 characters without look-alikes, in two groups. */
const EXAMPLE = "K7M2-Q9XD";
const emit = defineEmits<{ close: [confirmed: boolean] }>();
const { t } = useI18n();
</script>

<template>
    <UModal
        :title="t('gate.modal.title')"
        :description="t('gate.modal.description')"
        :close="{ onClick: () => emit('close', false) }"
        :ui="{ content: 'sm:max-w-2xl' }"
    >
        <template #body>
            <div class="flex flex-col gap-5" data-pseudonymization-modal>
                <div class="grid gap-4 sm:grid-cols-2">
                    <section class="flex flex-col gap-2 rounded-lg bg-elevated/60 p-4">
                        <h3 class="flex items-center gap-2 font-semibold text-highlighted">
                            <UIcon name="i-lucide-send" class="size-4 text-primary" />
                            {{ t("gate.modal.sent") }}
                        </h3>
                        <ul class="flex list-disc flex-col gap-1 ps-5 text-sm text-toned">
                            <li>{{ t("gate.modal.sentPictures") }}</li>
                            <li>
                                {{ t("gate.modal.sentPseudonym", { example: EXAMPLE }) }}
                            </li>
                            <li>{{ t("gate.modal.sentExercises") }}</li>
                        </ul>
                    </section>
                    <section class="flex flex-col gap-2 rounded-lg bg-elevated/60 p-4">
                        <h3 class="flex items-center gap-2 font-semibold text-highlighted">
                            <UIcon name="i-lucide-hard-drive" class="size-4 text-muted" />
                            {{ t("gate.modal.stays") }}
                        </h3>
                        <ul class="flex list-disc flex-col gap-1 ps-5 text-sm text-toned">
                            <li>{{ t("gate.modal.staysNames") }}</li>
                            <li>{{ t("gate.modal.staysBoxes") }}</li>
                            <li>{{ t("gate.modal.staysKey") }}</li>
                        </ul>
                    </section>
                </div>
                <p class="flex items-start gap-2 text-sm text-muted">
                    <UIcon name="i-lucide-info" class="mt-0.5 size-4 shrink-0" />
                    {{ t("gate.modal.caveat") }}
                </p>
                <p class="flex items-start gap-2 text-sm text-muted">
                    <UIcon name="i-lucide-lock" class="mt-0.5 size-4 shrink-0" />
                    {{ t("gate.modal.locks") }}
                </p>
            </div>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close', false)"
                />
                <UButton
                    icon="i-lucide-shield-check"
                    :label="t('gate.modal.confirm')"
                    data-confirm
                    @click="emit('close', true)"
                />
            </div>
        </template>
    </UModal>
</template>
