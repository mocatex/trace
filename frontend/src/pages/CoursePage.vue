<script setup lang="ts">
import { computed, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { fetchCourse } from "@/api/courses";
import { fetchExamsOfCourse, type ExamSummary } from "@/api/exams";
import AppPage from "@/components/AppPage.vue";
import CourseGradebook from "@/components/CourseGradebook.vue";
import ExamCard from "@/components/ExamCard.vue";
import LinkCard from "@/components/LinkCard.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useExamActions } from "@/composables/useExamActions";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { paths } from "@/router/paths";

/** One course: its class and module, its exams (newest first) and the gradebook. */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const undo = useUndo();
const course = useResource(() => fetchCourse(props.id));
const exams = useResource(() => fetchExamsOfCourse(props.id));
const gradebook = useTemplateRef("gradebook");
const { openExamModal, openExamFileModal, menu } = useExamActions(async () => {
    await Promise.all([exams.reload(), gradebook.value?.reload()]);
});

/** Exams waiting to be deleted (Undo still possible) are hidden. */
const shownExams = computed<ExamSummary[]>(() =>
    undo.withoutPending("exam", exams.data.value ?? []),
);

/** No new exams, changes or deletions while the class or the module is archived. */
const readOnly = computed<boolean>(() =>
    course.data.value ? courseArchived(course.data.value) : false,
);

/** E.g. "m319 · INF23a · HS26". */
const title = computed<string>(() => {
    const c = course.data.value;
    return c ? `${c.module.code} · ${c.school_class.name} · ${c.term}` : "";
});
</script>

<template>
    <AppPage>
        <UAlert
            v-if="course.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(course.error.value)"
        />
        <template v-else-if="course.data.value">
            <PageHeader
                kind="course"
                :title="`${course.data.value.module.code} · ${course.data.value.school_class.name}`"
                :subtitle="course.data.value.module.name"
                :trail="[
                    { label: t('nav.courses'), to: '/courses', icon: KINDS.course.icon },
                    { label: title },
                ]"
            >
                <template #badges>
                    <UBadge
                        :label="course.data.value.term"
                        color="neutral"
                        variant="subtle"
                        size="lg"
                    />
                </template>
            </PageHeader>
            <div class="grid gap-3 sm:grid-cols-2">
                <LinkCard
                    kind="class"
                    :to="paths.class(course.data.value.school_class.id)"
                    :prefix="t('courses.class')"
                    :title="course.data.value.school_class.name"
                    :note="
                        course.data.value.school_class.archived_at
                            ? t('common.archivedBadge')
                            : null
                    "
                />
                <LinkCard
                    kind="module"
                    :to="paths.module(course.data.value.module.id)"
                    :prefix="t('courses.module')"
                    :title="course.data.value.module.code"
                    :subtitle="course.data.value.module.name"
                    :note="course.data.value.module.archived_at ? t('common.archivedBadge') : null"
                />
            </div>
            <section class="flex flex-col gap-3">
                <SectionTitle :count="shownExams.length">{{ t("nav.exams") }}</SectionTitle>
                <UAlert
                    v-if="exams.error.value"
                    color="error"
                    variant="subtle"
                    :title="errorMessage(exams.error.value)"
                    :actions="[{ label: t('common.retry'), onClick: () => void exams.reload() }]"
                />
                <div v-else class="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
                    <ExamCard
                        v-for="exam in shownExams"
                        :key="exam.id"
                        :exam="exam"
                        :actions="menu([exam], { onCoursePage: true, readOnly })"
                    />
                    <div
                        v-if="!readOnly"
                        class="flex min-h-28 flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-accented transition-colors has-[[data-new-exam]:hover]:border-primary has-[[data-new-exam]:hover]:bg-primary/5"
                    >
                        <button
                            type="button"
                            class="flex flex-col items-center gap-1 rounded-lg px-4 py-1 text-muted transition-colors hover:text-primary focus-visible:outline-2 focus-visible:outline-primary"
                            data-new-exam
                            @click="openExamModal(id)"
                        >
                            <UIcon name="i-lucide-plus" class="size-6" />
                            <span class="font-medium">{{ t("exams.new") }}</span>
                        </button>
                        <UButton
                            icon="i-lucide-file-input"
                            color="neutral"
                            variant="link"
                            size="xs"
                            :label="t('examFile.importButton')"
                            data-import-exam-file
                            @click="openExamFileModal(id)"
                        />
                    </div>
                </div>
                <p v-if="readOnly && shownExams.length === 0" class="text-muted">
                    {{ t("exams.none") }}
                </p>
            </section>
            <CourseGradebook ref="gradebook" :course-id="id" :read-only="readOnly" />
        </template>
    </AppPage>
</template>
