<script setup lang="ts">
/**
 * What came out for one answer: the AI's flags and the consistency warnings, its transcription,
 * and the points per criterion with the feedback. With own points of the teacher, those, and the
 * AI's folded below; while they're entered (`editing`), the form.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import type { OwnGrade } from "@/api/review";
import InfoTip from "@/components/InfoTip.vue";
import { useFormat } from "@/composables/useFormat";

import FoldedSection from "./FoldedSection.vue";
import OwnGradeForm from "./OwnGradeForm.vue";
import PointsAndFeedback from "./PointsAndFeedback.vue";

const props = defineProps<{ detail: AnswerDetail; editing: boolean }>();
const emit = defineEmits<{ save: [own: OwnGrade] }>();

const { t } = useI18n();
const format = useFormat();

const grade = computed(() => props.detail.grade);

/** A consistency warning: what the cohort pass found, and the other answers it compared. */
function warningText(warning: AnswerDetail["warnings"][number]): string {
    const others: string[] = warning.pseudonyms.filter((p) => p !== props.detail.answer.pseudonym);
    return others.length > 0
        ? `${warning.description} ${t("cohort.comparedWith", { pseudonyms: others.join(", ") })}`
        : warning.description;
}

/** The AI's flags and TRACE's own. */
const FLAG_TYPES: readonly string[] = [
    "unreadable",
    "ambiguous",
    "off_rubric",
    "blank",
    "invalid_output",
    "partial",
];

/** "Hard to read", …; an unknown kind by its name. */
function flagLabel(type: string): string {
    return FLAG_TYPES.includes(type) ? t(`results.flags.${type}`) : type;
}
</script>

<template>
    <template v-if="grade">
        <div v-if="grade.flags.length > 0" class="flex flex-col gap-2">
            <UAlert
                v-for="(flag, i) in grade.flags"
                :key="i"
                color="warning"
                variant="subtle"
                icon="i-lucide-flag"
                :title="flagLabel(flag.type)"
                :description="
                    [flag.reason, flag.region_hint].filter(Boolean).join(' · ') || undefined
                "
                data-flag
            />
        </div>

        <UAlert
            v-for="warning in detail.warnings"
            :key="warning.id"
            color="warning"
            variant="subtle"
            icon="i-lucide-scale"
            :title="t('cohort.checkConsistency')"
            :description="warningText(warning)"
            data-warning
        />

        <section v-if="grade.transcription" class="flex flex-col gap-2">
            <h3 class="flex items-center gap-1.5 font-semibold text-highlighted">
                {{ t("results.transcription") }}
                <InfoTip :text="t('results.transcriptionHint')" />
            </h3>
            <pre
                class="overflow-x-auto rounded-lg bg-elevated p-3 font-mono text-sm whitespace-pre-wrap text-highlighted"
                data-transcription
                >{{ grade.transcription }}</pre>
        </section>

        <OwnGradeForm v-if="editing" :detail="detail" @save="(own) => emit('save', own)" />
        <template v-else-if="detail.own_grade">
            <PointsAndFeedback
                :title="t('review.yourPoints')"
                :breakdown="detail.own_grade.breakdown"
                :feedback="detail.own_grade.feedback"
            />
            <p v-if="detail.own_grade.reason" class="text-sm text-muted" data-own-reason>
                {{ t("review.reason") }}: {{ t(`review.reasons.${detail.own_grade.reason}`)
                }}<template v-if="detail.own_grade.note"> · {{ detail.own_grade.note }}</template>
            </p>
            <FoldedSection
                v-if="grade.breakdown.length > 0"
                :key="`ai-${detail.answer.sheet_id}`"
                icon="i-lucide-sparkles"
                data-ai-grade
            >
                <template #title>
                    {{ t("review.aiGrade") }}
                    <span v-if="grade.points !== null" class="font-normal text-muted tabular-nums">
                        ·
                        {{
                            t("results.points", {
                                points: format.points(grade.points),
                                max: format.points(detail.max_points),
                            })
                        }}
                    </span>
                </template>
                <div class="flex flex-col gap-4">
                    <PointsAndFeedback
                        :title="t('results.breakdown')"
                        :breakdown="grade.breakdown"
                        :feedback="grade.feedback"
                    />
                </div>
            </FoldedSection>
        </template>
        <PointsAndFeedback
            v-else
            :title="t('results.breakdown')"
            :about="
                (grade.rubric_version ?? 1) > 1
                    ? t('results.rubricVersion', {
                          n: grade.rubric_version,
                      })
                    : undefined
            "
            :breakdown="grade.breakdown"
            :feedback="grade.feedback"
        />
    </template>
</template>
