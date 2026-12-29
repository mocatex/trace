<script setup lang="ts">
/**
 * The frame of an exam's pages: its header (title and status; below them code, date, language,
 * a link to the course and whether it is an evaluation exam; Copy and Settings) and the step bar, with the step's page below. The bare address /exams/<id> opens the exam at its
 * current step.
 */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, provide, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";

import { fetchExam, type Exam } from "@/api/exams";
import { prefetchMarkScale } from "@/api/marks";
import AppPage from "@/components/AppPage.vue";
import ExamSettingsPanel from "@/components/ExamSettingsPanel.vue";
import LateReleaseNote from "@/components/LateReleaseNote.vue";
import PageHeader from "@/components/PageHeader.vue";
import StepBar, { type StepItem } from "@/components/StepBar.vue";
import { useArchiving } from "@/composables/useArchiving";
import { useExamActions } from "@/composables/useExamActions";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import {
    contentChangeable,
    examArchived,
    examTotal,
    finestPointStep,
    statusLook,
    structureChangeable,
} from "@/examState";
import { currentStep, stepsOf, stepState, type StepKey } from "@/examSteps";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { paths } from "@/router/paths";

import { EXAM_KEY } from "./examContext";

const props = defineProps<{ id: number }>();

const { t } = useI18n();
const route = useRoute();
const router = useRouter();
const format = useFormat();
const toast = useToast();
const overlay = useOverlay();
const exam = useResource(() => fetchExam(props.id));
provide(EXAM_KEY, exam);
const { openCopyModal } = useExamActions(exam.reload);
const setArchived = useArchiving("exams", exam.reload);

/** The step whose page is shown; none on the bare address, which then moves on to where the
 * exam's work continues. */
const shown = computed<StepKey | undefined>(() => route.meta.step);
watch(
    [exam.data, shown],
    ([current, step]) => {
        // The bare address, or a step this exam doesn't have (Evaluation of a normal exam).
        if (current && (step === undefined || !stepsOf(current).some((s) => s.key === step))) {
            void router.replace(paths.exam(current.id, currentStep(current)));
        }
    },
    { immediate: true },
);

// Fetches the mark table ahead, so it's there the moment the settings open.
watch(exam.data, (current) => {
    if (current) {
        prefetchMarkScale({
            pointsForTopMark: current.grade_scale.points_for_top_mark ?? examTotal(current),
            pointStep: finestPointStep(current, current.settings.point_step),
        });
    }
});

const steps = computed<StepItem[]>(() => {
    const current: Exam | undefined = exam.data.value;
    if (!current) {
        return [];
    }
    return stepsOf(current).map((step) => ({
        key: step.key,
        label: t(`steps.${step.key}`),
        icon: step.icon,
        state: stepState(step.key, current),
        to: paths.exam(current.id, step.key),
    }));
});

/** The settings panel; after "Save" the page shows the new values (code, date, …). */
async function openSettings(current: Exam): Promise<void> {
    const panel = overlay.create(ExamSettingsPanel, { destroyOnClose: true });
    const saved: Exam | undefined = await panel.open({
        exam: current,
        readOnly: !contentChangeable(current),
        codeLocked: !structureChangeable(current),
    }).result;
    if (saved) {
        await exam.reload();
        toast.add({ title: t("examSettings.saved"), icon: "i-lucide-check" });
    }
}
</script>

<template>
    <AppPage>
        <UAlert
            v-if="exam.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(exam.error.value)"
        />
        <template v-else-if="exam.data.value">
            <PageHeader
                kind="exam"
                :title="exam.data.value.title"
                :trail="[
                    { label: t('nav.exams'), to: '/exams', icon: KINDS.exam.icon },
                    { label: exam.data.value.title },
                ]"
            >
                <template #badges>
                    <UBadge
                        :label="t(`exams.states.${statusLook(exam.data.value).key}`)"
                        :color="statusLook(exam.data.value).color"
                        variant="subtle"
                        size="lg"
                    />
                </template>
                <template #subtitle>
                    <span class="font-mono" data-exam-code>{{ exam.data.value.exam_code }}</span>
                    · {{ format.date(exam.data.value.exam_date) }} ·
                    {{ t(`exams.languages.${exam.data.value.language}`) }} ·
                    <ULink
                        :to="paths.course(exam.data.value.course.id)"
                        class="text-muted hover:text-highlighted hover:underline"
                        data-course-link
                    >
                        {{ exam.data.value.course.module.code }} ·
                        {{ exam.data.value.course.school_class.name }}
                    </ULink>
                    <span
                        v-if="exam.data.value.is_evaluation"
                        :title="t('exams.evaluationHelp')"
                        data-evaluation
                    >
                        · {{ t("exams.evaluationBadge") }}</span
                    >
                    <UBadge
                        v-if="examArchived(exam.data.value)"
                        :label="t('common.archivedBadge')"
                        color="neutral"
                        variant="soft"
                        size="sm"
                        class="ms-1.5 align-middle"
                    />
                </template>
                <template #actions>
                    <UButton
                        v-if="exam.data.value.archived_at"
                        icon="i-lucide-archive-restore"
                        color="neutral"
                        variant="outline"
                        :label="t('common.unarchive')"
                        data-unarchive
                        @click="setArchived([exam.data.value.id], false)"
                    />
                    <UButton
                        icon="i-lucide-copy"
                        color="neutral"
                        variant="outline"
                        :label="t('exams.copy')"
                        @click="openCopyModal(exam.data.value)"
                    />
                    <UButton
                        icon="i-lucide-settings-2"
                        color="neutral"
                        variant="outline"
                        :label="t('examSettings.open')"
                        @click="openSettings(exam.data.value)"
                    />
                </template>
            </PageHeader>

            <StepBar :items="steps" :shown="shown" />

            <LateReleaseNote :exam="exam.data.value" @changed="exam.reload" />

            <RouterView />
        </template>
    </AppPage>
</template>
