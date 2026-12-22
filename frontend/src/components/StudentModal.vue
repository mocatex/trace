<script setup lang="ts">
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { addStudent, editStudent, type Student } from "@/api/students";
import { errorMessage } from "@/i18n";

/**
 * Add students to class `classId` one after the other (the dialog stays open and clears
 * itself after each one), or edit `student`. Closes with how many were saved.
 */
const props = defineProps<{ classId: number; student?: Student }>();
const emit = defineEmits<{ close: [saved?: number] }>();

const { t } = useI18n();

const lastName = ref<string>(props.student?.last_name ?? "");
const firstName = ref<string>(props.student?.first_name ?? "");
const error = ref<string>();
const saving = ref<boolean>(false);
/** Students added while the dialog was open (shown in the dialog, reported on close). */
const added = ref<string[]>([]);
const firstField = useTemplateRef<{ inputRef?: HTMLInputElement }>("firstField");

const complete = computed<boolean>(
    () => lastName.value.trim() !== "" && firstName.value.trim() !== "",
);

async function save(): Promise<void> {
    if (!complete.value) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    const input = {
        last_name: lastName.value.trim(),
        first_name: firstName.value.trim(),
    };
    try {
        if (props.student) {
            await editStudent(props.student.id, input);
            emit("close", 1);
            return;
        }
        const saved: Student = await addStudent(props.classId, input);
        added.value = [...added.value, `${saved.first_name} ${saved.last_name}`];
        lastName.value = "";
        firstName.value = "";
        firstField.value?.inputRef?.focus(); // ready for the next student
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This student is already in the class."
    } finally {
        saving.value = false;
    }
}

function close(): void {
    emit("close", added.value.length || undefined);
}
</script>

<template>
    <UModal
        :title="student ? t('students.editTitle') : t('students.add')"
        :description="student ? undefined : t('students.addHint')"
        :close="{ onClick: close }"
        @update:open="(open: boolean) => !open && close()"
    >
        <template #body>
            <form id="student-form" class="flex flex-col gap-4" @submit.prevent="save">
                <div class="grid gap-4 sm:grid-cols-2">
                    <UFormField :label="t('students.lastName')" required>
                        <UInput
                            ref="firstField"
                            v-model="lastName"
                            placeholder="Müller"
                            autofocus
                            class="w-full"
                        />
                    </UFormField>
                    <UFormField :label="t('students.firstName')" required>
                        <UInput v-model="firstName" placeholder="Anna" class="w-full" />
                    </UFormField>
                </div>
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
                <p v-if="added.length" class="flex items-start gap-2 text-sm text-muted">
                    <UIcon name="i-lucide-check" class="mt-0.5 size-4 shrink-0 text-success" />
                    <span>{{ t("students.addedSoFar", { names: added.join(", ") }) }}</span>
                </p>
            </form>
        </template>
        <template #footer>
            <div class="flex w-full justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="added.length ? t('common.done') : t('common.cancel')"
                    @click="close"
                />
                <UButton
                    type="submit"
                    form="student-form"
                    :label="student ? t('common.save') : t('students.addOne')"
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
