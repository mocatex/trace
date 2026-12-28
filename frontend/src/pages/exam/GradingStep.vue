<script setup lang="ts">
/**
 * The Grading step. While the scans come in: the gate before grading (GatePanel). Once the
 * pseudonymization is confirmed: that it is, with "Back to the scans" (GateConfirmed), the
 * calibration examples when they're on (CalibrationCard), the grading run (GradingRun), its
 * results (GradingResults), and what the AI gets.
 */
import { ref, watchEffect } from "vue";
import { useI18n } from "vue-i18n";

import AiSamples from "@/components/AiSamples.vue";
import EmptyState from "@/components/EmptyState.vue";
import { useGradingRuns } from "@/composables/useGradingRuns";
import { paths } from "@/router/paths";

import CalibrationCard from "./CalibrationCard.vue";
import { useExamOfPage } from "./examContext";
import GateConfirmed from "./GateConfirmed.vue";
import GatePanel from "./GatePanel.vue";
import GradingResults from "./GradingResults.vue";
import GradingRun from "./GradingRun.vue";

const { t } = useI18n();
const exam = useExamOfPage();
/** Changes whenever the run has graded more, so the results load again. */
const resultsVersion = ref<string>("");
/** No answer has a result yet and no run was started: no results to show (until the run
 * panel has loaded, none are shown either). */
const untouched = ref<boolean>(true);
/** Counts up when a calibration example or a single answer changed: the run's counts load
 * again. */
const refreshes = ref<number>(0);

// On this step, a run of this exam that has ended counts as seen: the sidebar lets it go.
const { seeExam } = useGradingRuns();
watchEffect(() => {
    const id: number | undefined = exam.data.value?.id;
    if (id !== undefined) {
        seeExam(id);
    }
});
</script>

<template>
    <template v-if="exam.data.value">
        <div v-if="exam.data.value.status === 'setup'" class="flex flex-col items-center gap-4">
            <EmptyState icon="i-lucide-sparkles" :text="t('gate.notStarted')" class="w-full" />
            <UButton
                icon="i-lucide-scan-line"
                color="neutral"
                variant="outline"
                :label="t('regions.toScans')"
                :to="paths.exam(exam.data.value.id, 'scans')"
            />
        </div>
        <GatePanel
            v-else-if="exam.data.value.status === 'ingest'"
            :exam="exam.data.value"
            @changed="void exam.reload()"
        />
        <div v-else class="flex flex-col gap-10">
            <GateConfirmed :exam="exam.data.value" />

            <CalibrationCard :exam="exam.data.value" @changed="refreshes++" />

            <GradingRun
                :exam="exam.data.value"
                :refresh="refreshes"
                @changed="void exam.reload()"
                @progress="(version) => (resultsVersion = version)"
                @untouched="(value) => (untouched = value)"
            />

            <GradingResults
                v-if="!untouched"
                :exam="exam.data.value"
                :version="resultsVersion"
                @changed="refreshes++"
            />

            <AiSamples :exam="exam.data.value" foldable />
        </div>
    </template>
</template>
