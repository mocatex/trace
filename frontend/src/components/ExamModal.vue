<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchCourses, type Course } from "@/api/courses";
import { copyExam, createExam, suggestExamCode, type Exam, type ExamSummary } from "@/api/exams";
import DateInput from "@/components/DateInput.vue";
import InfoLabel from "@/components/InfoLabel.vue";
import { todayIso } from "@/format";
import { errorMessage } from "@/i18n";

/**
 * Create an exam: title, date and exam code (TRACE's suggestion, editable). Opened from a
 * course (`courseId`) or from the Exams page, where the course is chosen here. Every exam
 * starts as a class exam; settings and variants are set on its page. With `source`: copy
 * that exam into the course chosen here (its title to start with). Closes with the new
 * exam, or nothing.
 */
const props = defineProps<{ courseId?: number; source?: ExamSummary }>();
const emit = defineEmits<{ close: [saved?: Exam] }>();

const { t } = useI18n();

const courseId = ref<number | undefined>(props.courseId);
const title = ref<string>(props.source?.title ?? "");
const examDate = ref<string>(todayIso());
const code = ref<string>("");
/** A past exam, graded by hand, to measure the AI; a copy is always a normal exam. */
const isEvaluation = ref<boolean>(false);
/** The code TRACE suggested; a code the teacher typed isn't replaced by a new suggestion. */
const suggested = ref<string>("");

const courses = ref<Course[]>([]);
const error = ref<string>();
const saving = ref<boolean>(false);

onMounted(async () => {
    try {
        courses.value = await fetchCourses(false);
    } catch (caught: unknown) {
        error.value = errorMessage(caught);
    }
});

function courseLabel(course: Course): string {
    return `${course.module.code} · ${course.school_class.name} · ${course.term}`;
}

/** Courses of active classes whose module is active too: exams can be created there. */
const courseChoices = computed(() =>
    courses.value
        .filter((c) => !c.module.archived_at)
        .map((c) => ({
            label: courseLabel(c),
            description: c.module.name ?? undefined,
            value: c.id,
        })),
);

/** The title's second line: the course the exam is for. */
const description = computed<string | undefined>(() => {
    if (props.source) {
        return t("exams.copyDescription", { title: props.source.title });
    }
    const course = courses.value.find((c) => c.id === props.courseId);
    return course ? t("exams.forCourse", { course: courseLabel(course) }) : undefined;
});

watch(
    courseId,
    async (id) => {
        if (id === undefined) {
            return;
        }
        try {
            const next: string = await suggestExamCode(id);
            if (code.value === "" || code.value === suggested.value) {
                code.value = next;
            }
            suggested.value = next;
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    },
    { immediate: true },
);

const complete = computed<boolean>(
    () =>
        courseId.value !== undefined &&
        title.value.trim() !== "" &&
        examDate.value !== "" &&
        code.value.trim() !== "",
);

async function save(): Promise<void> {
    if (!complete.value || courseId.value === undefined) {
        return;
    }
    saving.value = true;
    error.value = undefined;
    const exam = {
        title: title.value.trim(),
        exam_date: examDate.value,
        exam_code: code.value.trim(),
    };
    try {
        const saved: Exam = props.source
            ? await copyExam(props.source.id, { ...exam, course_id: courseId.value })
            : await createExam(courseId.value, { ...exam, is_evaluation: isEvaluation.value });
        emit("close", saved);
    } catch (caught: unknown) {
        error.value = errorMessage(caught); // e.g. "This code is already used by another exam"
    } finally {
        saving.value = false;
    }
}
</script>

<template>
    <UModal
        :title="source ? t('exams.copyTitle', { code: source.exam_code }) : t('exams.new')"
        :description="description"
        :close="{ onClick: () => emit('close') }"
    >
        <template #body>
            <form id="exam-form" class="flex flex-col gap-5" @submit.prevent="save">
                <UFormField
                    v-if="props.courseId === undefined"
                    :label="source ? t('exams.copyInto') : t('exams.course')"
                    required
                >
                    <USelectMenu
                        v-model="courseId"
                        :items="courseChoices"
                        value-key="value"
                        :placeholder="t('exams.chooseCourse')"
                        :search-input="{ placeholder: t('common.search') }"
                        class="w-full"
                    />
                </UFormField>
                <UFormField :label="t('exams.title')" required>
                    <UInput
                        v-model="title"
                        :placeholder="t('exams.titlePlaceholder')"
                        maxlength="100"
                        autofocus
                        class="w-full"
                    />
                </UFormField>
                <UFormField :label="t('exams.date')" required>
                    <DateInput v-model="examDate" />
                </UFormField>
                <UFormField :help="t('exams.codeRules')" required>
                    <template #label>
                        <InfoLabel :label="t('exams.code')" :info="t('exams.codeInfo')" />
                    </template>
                    <UInput
                        v-model="code"
                        maxlength="20"
                        class="w-full"
                        :ui="{ base: 'font-mono uppercase' }"
                    />
                </UFormField>
                <USwitch
                    v-if="!source"
                    v-model="isEvaluation"
                    :label="t('exams.evaluation')"
                    :description="t('exams.evaluationHelp')"
                    data-evaluation-switch
                />
                <UAlert
                    v-if="source"
                    color="neutral"
                    variant="subtle"
                    icon="i-lucide-copy"
                    :description="t('exams.copyInfo')"
                />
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
                    form="exam-form"
                    :label="source ? t('exams.copyButton') : t('common.create')"
                    :loading="saving"
                    :disabled="!complete"
                />
            </div>
        </template>
    </UModal>
</template>
