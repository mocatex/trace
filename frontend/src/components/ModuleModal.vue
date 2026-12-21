<script setup lang="ts">
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { createModule, editModule, type Module } from "@/api/modules";
import { errorMessage } from "@/i18n";

/** The backend's rule for codes: they end up in exam codes and file names. */
const CODE_PATTERN = /^[A-Za-z0-9._-]{1,20}$/;

/** Create a module, or edit `module`. Closes with the saved module, or nothing. */
const props = defineProps<{ module?: Module }>();
const emit = defineEmits<{ close: [saved?: Module] }>();

const { t } = useI18n();
const code = ref(props.module?.code ?? "");
const name = ref(props.module?.name ?? "");
const error = ref<string>();
const saving = ref(false);

const codeValid = computed(() => CODE_PATTERN.test(code.value.trim()));

async function save(): Promise<void> {
    saving.value = true;
    error.value = undefined;
    const input = { code: code.value.trim(), name: name.value.trim() || null };
    try {
        const saved: Module = props.module
            ? await editModule(props.module.id, input)
            : await createModule(input);
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "A module with this code exists already."
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="module ? t('modules.editTitle') : t('modules.new')"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="module-form" class="flex flex-col gap-4" @submit.prevent="save">
                <UFormField
                    :label="t('modules.code')"
                    :help="t('modules.codeHelp')"
                    :error="code !== '' && !codeValid ? t('modules.codeInvalid') : error"
                    required
                >
                    <UInput v-model="code" placeholder="m319" autofocus class="w-full" />
                </UFormField>
                <UFormField :label="t('modules.name')" :hint="t('modules.nameHelp')">
                    <UInput
                        v-model="name"
                        placeholder="Applikationen entwerfen und entwickeln"
                        class="w-full"
                    />
                </UFormField>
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
                    form="module-form"
                    :label="module ? t('common.save') : t('common.create')"
                    :loading="saving"
                    :disabled="!codeValid"
                />
            </div>
        </template>
    </UModal>
</template>
