<script setup lang="ts">
/**
 * On the Grading step once the pseudonymization is confirmed: one line saying so, "Late exam" for
 * an absent student (useLateExams), and "Back to the scans" for a late scan (useBackToScans asks
 * first); below, who writes later.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import InfoTip from "@/components/InfoTip.vue";
import LateExamButton from "@/components/LateExamButton.vue";
import LatePlans from "@/components/LatePlans.vue";
import { useBackToScans } from "@/composables/useBackToScans";
import { useLateExams } from "@/composables/useLateExams";
import { courseArchived } from "@/examState";
import { paths } from "@/router/paths";

import { useExamOfPage } from "./examContext";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();
const shared = useExamOfPage();
const { busy, goBack } = useBackToScans(shared.reload);
const late = useLateExams(() => props.exam, shared.reload);

const canGoBack = computed<boolean>(
    () => ["grading", "review"].includes(props.exam.status) && !courseArchived(props.exam.course),
);

/** That's where a late scan goes. */
function back(): void {
    void goBack(props.exam, paths.exam(props.exam.id, "scans"));
}
</script>

<template>
    <div class="flex flex-col gap-3">
        <!-- One quiet line: what matters on this step is the run and its results below it. -->
        <section class="flex flex-wrap items-center gap-x-2 text-sm text-muted" data-confirmed>
            <UIcon name="i-lucide-shield-check" class="size-4 shrink-0 text-success" />
            <span>{{ t("gate.done.title") }}</span>
            <InfoTip :text="t('gate.done.text')" />
            <div class="ms-auto flex flex-wrap items-center gap-1">
                <LateExamButton :late="late" variant="ghost" />
                <UButton
                    v-if="canGoBack"
                    icon="i-lucide-undo-2"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :label="t('gate.done.back')"
                    :loading="busy"
                    data-back-to-scans
                    @click="back"
                />
            </div>
        </section>
        <LatePlans :exam="exam" :late="late" />
    </div>
</template>
