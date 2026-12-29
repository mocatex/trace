<script setup lang="ts">
/** Corrects a student's name, in the student panel. */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { editStudent } from "@/api/students";
import { errorMessage } from "@/i18n";

const props = defineProps<{ student: { id: number; last_name: string; first_name: string } }>();
const emit = defineEmits<{ saved: []; cancel: [] }>();

const { t } = useI18n();

const lastName = ref<string>(props.student.last_name);
const firstName = ref<string>(props.student.first_name);
const error = ref<string>();
const saving = ref<boolean>(false);
const complete = computed<boolean>(
    () => lastName.value.trim() !== "" && firstName.value.trim() !== "",
);

async function save(): Promise<void> {
    if (!complete.value) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    try {
        await editStudent(props.student.id, {
            last_name: lastName.value.trim(),
            first_name: firstName.value.trim(),
        });
        emit("saved");
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This student is already in the class."
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <form
        class="flex flex-col gap-4 rounded-lg bg-elevated/50 p-4 ring-1 ring-default"
        data-name-form
        @submit.prevent="save"
    >
        <div class="grid gap-4 sm:grid-cols-2">
            <UFormField :label="t('students.lastName')" required>
                <UInput v-model="lastName" autofocus class="w-full" name="last_name" />
            </UFormField>
            <UFormField :label="t('students.firstName')" required>
                <UInput v-model="firstName" class="w-full" name="first_name" />
            </UFormField>
        </div>
        <UAlert v-if="error" color="error" variant="subtle" :title="error" />
        <div class="flex justify-end gap-2">
            <UButton
                color="neutral"
                variant="ghost"
                :label="t('common.cancel')"
                @click="emit('cancel')"
            />
            <UButton
                type="submit"
                :label="t('common.save')"
                :loading="saving"
                :disabled="!complete"
            />
        </div>
    </form>
</template>
