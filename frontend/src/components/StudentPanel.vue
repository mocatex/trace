<script setup lang="ts">
/**
 * One student in a panel on the right (spec §4.9): their marks in every course, with the reports
 * and what they contested; the name can be corrected here. ‹ and › go through `order`, the
 * students of the list behind it. `changed`: the name was corrected.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref, shallowRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchStudentMarks, type StudentMarks } from "@/api/gradebook";
import StudentCourseMarks from "@/components/StudentCourseMarks.vue";
import StudentNameForm from "@/components/StudentNameForm.vue";
import { errorMessage } from "@/i18n";
import { studentName } from "@/matching";
import { paths } from "@/router/paths";

const props = defineProps<{ order: readonly number[] }>();
const emit = defineEmits<{ changed: [] }>();
/** The student's id; undefined: closed. */
const shown = defineModel<number | undefined>({ required: true });
/** The name's form is open. */
const editing = defineModel<boolean>("editing", { default: false });

const { t } = useI18n();
const toast = useToast();

const found = shallowRef<StudentMarks>();
const error = ref<unknown>(null);

async function load(): Promise<void> {
    const id: number | undefined = shown.value;
    if (id === undefined) {
        return;
    }
    try {
        const marks: StudentMarks = await fetchStudentMarks(id);
        if (shown.value === id) {
            found.value = marks;
            error.value = null;
        }
    } catch (caught: unknown) {
        if (shown.value === id) {
            error.value = caught;
        }
    }
}
watch(
    shown,
    (id, before) => {
        if (id !== undefined && before === undefined) {
            found.value = undefined; // not the one shown the last time
            error.value = null;
        }
        void load();
    },
    { immediate: true },
);

const index = computed<number>(() =>
    shown.value === undefined ? -1 : props.order.indexOf(shown.value),
);
const open = computed<boolean>({
    get: () => shown.value !== undefined,
    set: (value) => {
        if (!value) {
            editing.value = false;
            shown.value = undefined;
        }
    },
});
const title = computed<string>(() => {
    const student = found.value?.student;
    return student ? studentName(student) : "…";
});
const readOnly = computed<boolean>(() => Boolean(found.value?.school_class.archived_at));

function go(step: number): void {
    const next: number | undefined = props.order[index.value + step];
    if (next !== undefined) {
        editing.value = false;
        shown.value = next;
    }
}

async function renamed(): Promise<void> {
    editing.value = false;
    toast.add({ title: t("students.saved"), icon: "i-lucide-check" });
    emit("changed");
    await load();
}
</script>

<template>
    <USlideover
        v-model:open="open"
        :title="title"
        :dismissible="!editing"
        :ui="{ content: 'sm:max-w-xl', wrapper: 'min-w-0 flex-1', close: 'static' }"
    >
        <template #description>
            <span v-if="found" class="flex items-center gap-2">
                <RouterLink :to="paths.class(found.school_class.id)" class="hover:text-primary">{{
                    found.school_class.name
                }}</RouterLink>
                <UBadge
                    v-if="found.left"
                    :label="t('students.leftBadge')"
                    color="neutral"
                    variant="subtle"
                    size="sm"
                />
            </span>
        </template>
        <template #actions>
            <div class="ms-6 me-1.5 flex shrink-0 items-center gap-1 border-e border-default pe-3">
                <UButton
                    icon="i-lucide-pencil"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="!found || readOnly || editing"
                    :aria-label="t('studentPanel.edit')"
                    :title="t('studentPanel.edit')"
                    data-edit-name
                    @click="editing = true"
                />
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index <= 0"
                    :aria-label="t('studentPanel.previous')"
                    data-previous
                    @click="go(-1)"
                />
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index < 0 || index >= order.length - 1"
                    :aria-label="t('studentPanel.next')"
                    data-next
                    @click="go(1)"
                />
            </div>
        </template>
        <template #body>
            <UAlert
                v-if="error"
                color="error"
                variant="subtle"
                icon="i-lucide-circle-alert"
                :title="errorMessage(error)"
            />
            <USkeleton v-else-if="!found" class="h-40 w-full" />
            <div v-else class="flex flex-col gap-5" data-student-panel>
                <StudentNameForm
                    v-if="editing && !readOnly"
                    :key="found.student.id"
                    :student="found.student"
                    @saved="renamed"
                    @cancel="editing = false"
                />
                <StudentCourseMarks
                    v-for="course in found.courses"
                    :key="course.id"
                    :course="course"
                />
                <p v-if="found.courses.length === 0" class="text-muted">
                    {{ t("studentPanel.none") }}
                </p>
            </div>
        </template>
    </USlideover>
</template>
