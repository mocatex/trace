<script setup lang="ts">
/** The teacher's own grade of a calibration example, folded: the AI's is the one that counts. */
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import InfoTip from "@/components/InfoTip.vue";
import { useFormat } from "@/composables/useFormat";

import CriterionPoints from "./CriterionPoints.vue";
import FoldedSection from "./FoldedSection.vue";

defineProps<{ example: NonNullable<AnswerDetail["example"]>; maxPoints: number }>();

const { t } = useI18n();
const format = useFormat();
</script>

<template>
    <FoldedSection icon="i-lucide-graduation-cap" data-example>
        <template #title>
            {{ t("calibration.panelTitle") }}
            <span v-if="example.points !== null" class="font-normal text-muted tabular-nums">
                ·
                {{
                    t("results.points", {
                        points: format.points(example.points),
                        max: format.points(maxPoints),
                    })
                }}
            </span>
            <InfoTip :text="t('calibration.panelNote')" />
        </template>
        <div class="flex flex-col gap-2">
            <CriterionPoints v-if="example.breakdown.length > 0" :items="example.breakdown" />
            <p v-if="example.comment" class="text-sm text-muted">{{ example.comment }}</p>
        </div>
    </FoldedSection>
</template>
