<script setup lang="ts">
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import { createClass, renameClass, type SchoolClass } from "@/api/classes";
import { errorMessage } from "@/i18n";

/** Create a class, or rename `schoolClass`. Closes with the saved class, or nothing. */
const props = defineProps<{ schoolClass?: { id: number; name: string } }>();
const emit = defineEmits<{ close: [saved?: SchoolClass] }>();

const { t } = useI18n();
const name = ref(props.schoolClass?.name ?? "");
const error = ref<string>();
const saving = ref(false);

async function save(): Promise<void> {
    saving.value = true;
    error.value = undefined;
    try {
        const saved: SchoolClass = props.schoolClass
            ? await renameClass(props.schoolClass.id, name.value)
            : await createClass(name.value);
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "A class with this name exists already."
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="schoolClass ? t('classes.rename') : t('classes.new')"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="class-name-form" @submit.prevent="save">
                <UFormField :label="t('classes.name')" :error="error" required>
                    <UInput
                        v-model="name"
                        :placeholder="t('classes.namePlaceholder')"
                        autofocus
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
                    form="class-name-form"
                    :label="schoolClass ? t('common.save') : t('common.create')"
                    :loading="saving"
                    :disabled="name.trim() === ''"
                />
            </div>
        </template>
    </UModal>
</template>
