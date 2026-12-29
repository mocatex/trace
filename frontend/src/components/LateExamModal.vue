<script setup lang="ts">
/**
 * "Late exam": who of the students without a copy writes the exam later, and which version: one
 * there is, or a new variant copied from one. Closes with the choice; useLateExams does it.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { ExamForm } from "@/api/exams";
import type { LateStudent } from "@/api/lateExams";
import type { LatePlan } from "@/composables/useLateExams";
import { formsInUse } from "@/examState";
import { studentName } from "@/matching";

const props = defineProps<{ forms: ExamForm[]; students: LateStudent[] }>();
const emit = defineEmits<{ close: [plan?: LatePlan] }>();
const { t } = useI18n();

function formName(form: ExamForm): string {
    return form.kind === "variant"
        ? t("exams.variant", { label: form.label ?? "" })
        : t("lateExams.sameVersion");
}

function versionNote(form: ExamForm): string {
    if (form.in_preparation) {
        return "lateExams.inPreparation";
    }
    return form.added_late ? "lateExams.versionLate" : "lateExams.versionThere";
}

/** Who is chosen; the only one is, from the start. */
const chosen = ref<string[]>(
    props.students.length === 1 ? props.students.map((s) => String(s.id)) : [],
);
const people = computed(() =>
    props.students.map((student) => {
        const planned: ExamForm | undefined = props.forms.find(
            (form) => form.id === student.late_form_id,
        );
        return {
            value: String(student.id),
            label: studentName(student),
            description: planned
                ? t("lateExams.alreadyPlanned", { version: formName(planned) })
                : undefined,
        };
    }),
);

/** A form's id as text, or "new"; the version planned already, if there's only one student. */
const version = ref<string | undefined>(
    props.students.length === 1 && props.students[0]?.late_form_id
        ? String(props.students[0].late_form_id)
        : undefined,
);
const versions = computed(() => [
    ...props.forms.map((form) => ({
        value: String(form.id),
        label: formName(form),
        description: t(versionNote(form)),
    })),
    { value: "new", label: t("lateExams.newVariant"), description: t("lateExams.newVariantHint") },
]);

const sources = computed(() =>
    props.forms.map((form) => ({ value: form.id, label: formName(form) })),
);
const copyFrom = ref<number | undefined>(formsInUse(props)[0]?.id ?? props.forms[0]?.id);

const complete = computed<boolean>(() => chosen.value.length > 0 && version.value !== undefined);

function choose(upload: boolean): void {
    if (!complete.value) {
        return;
    }
    const studentIds: number[] = chosen.value.map(Number);
    if (version.value !== "new") {
        emit("close", { studentIds, version: Number(version.value), upload });
    } else if (copyFrom.value !== undefined) {
        emit("close", { studentIds, version: "new", copyFrom: copyFrom.value });
    }
}
</script>

<template>
    <UModal
        :title="t('lateExams.title')"
        :description="t('lateExams.description')"
        :close="{ onClick: () => emit('close') }"
        :ui="{ content: 'sm:max-w-2xl' }"
    >
        <template #body>
            <div class="flex flex-col gap-6" data-late-form>
                <UFormField :label="t('lateExams.who')" required>
                    <UCheckboxGroup
                        v-model="chosen"
                        :items="people"
                        :ui="{ fieldset: 'max-h-56 gap-y-2 overflow-y-auto' }"
                        data-late-students
                    />
                </UFormField>
                <UFormField :label="t('lateExams.version')" required>
                    <URadioGroup
                        v-model="version"
                        :items="versions"
                        variant="card"
                        :ui="{ fieldset: 'grid gap-3 sm:grid-cols-2', item: 'w-full' }"
                        data-late-version
                    />
                </UFormField>
                <UFormField
                    v-if="version === 'new' && forms.length > 1"
                    :label="t('lateExams.copyFrom')"
                >
                    <USelect v-model="copyFrom" :items="sources" class="w-56" />
                </UFormField>
            </div>
        </template>
        <template #footer>
            <div class="flex w-full flex-wrap justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    @click="emit('close')"
                />
                <UButton
                    v-if="version === 'new'"
                    icon="i-lucide-copy-plus"
                    :label="t('lateExams.createVariant')"
                    :disabled="!complete"
                    data-late-create
                    @click="choose(false)"
                />
                <template v-else>
                    <UButton
                        color="neutral"
                        variant="outline"
                        :label="t('lateExams.onlyNote')"
                        :disabled="!complete"
                        data-late-note
                        @click="choose(false)"
                    />
                    <UButton
                        icon="i-lucide-upload"
                        :label="t('lateExams.uploadScan')"
                        :disabled="!complete"
                        data-late-upload
                        @click="choose(true)"
                    />
                </template>
            </div>
        </template>
    </UModal>
</template>
