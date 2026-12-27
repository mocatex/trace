<script setup lang="ts">
/**
 * A figure's new name. Texts that place the figure follow it (the backend changes them).
 * Closes with the exercise as it is afterwards, or nothing.
 */
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exercise } from "@/api/exercises";
import { renameFigure, type Figure } from "@/api/figures";
import InfoLabel from "@/components/InfoLabel.vue";
import { errorMessage } from "@/i18n";

const props = defineProps<{ figure: Figure }>();
const emit = defineEmits<{ close: [renamed?: Exercise] }>();

const { t } = useI18n();

const name = ref<string>(props.figure.name);
const error = ref<string>();
const saving = ref<boolean>(false);

async function save(): Promise<void> {
    saving.value = true;
    error.value = undefined;
    try {
        emit("close", await renameFigure(props.figure.id, name.value));
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "Another figure of this exercise has this name"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="t('figures.renameTitle', { name: figure.name })"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="figure-name-form" class="flex flex-col gap-4" @submit.prevent="save">
                <UFormField :help="t('figures.nameRules')" required>
                    <template #label>
                        <InfoLabel :label="t('figures.name')" :info="t('figures.nameInfo')" />
                    </template>
                    <UInput
                        v-model="name"
                        maxlength="40"
                        autofocus
                        class="w-full"
                        :ui="{ base: 'font-mono' }"
                    />
                </UFormField>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    type="submit"
                    form="figure-name-form"
                    :label="t('common.save')"
                    :loading="saving"
                    :disabled="name.trim() === ''"
                />
            </div>
        </template>
    </UModal>
</template>
