<script setup lang="ts">
/**
 * An exam as a card (course page): title, date and code, and what it still needs (in
 * setup) or its state. A click anywhere opens the exam; the ⋮ button and right-click show
 * `actions`. All cards are equally high.
 */
import type { DropdownMenuItem } from "@nuxt/ui";
import { useI18n } from "vue-i18n";

import type { ExamSummary } from "@/api/exams";
import EvaluationBadge from "@/components/EvaluationBadge.vue";
import KindIcon from "@/components/KindIcon.vue";
import ReadinessHint from "@/components/ReadinessHint.vue";
import { useFormat } from "@/composables/useFormat";
import { statusLook } from "@/examState";
import { paths } from "@/router/paths";

defineProps<{ exam: ExamSummary; actions: DropdownMenuItem[][] }>();

const { t } = useI18n();
const format = useFormat();
</script>

<template>
    <UContextMenu :items="actions" :disabled="actions.length === 0">
        <article
            class="group relative flex items-start gap-4 rounded-xl border border-default bg-default p-4 transition hover:border-accented hover:shadow-sm"
        >
            <KindIcon kind="exam" />
            <div class="flex min-w-0 flex-1 flex-col gap-1">
                <div class="flex items-center gap-2">
                    <!-- The link covers the whole card (after:inset-0); the ⋮ button sits above it. -->
                    <RouterLink
                        :to="paths.exam(exam.id)"
                        class="truncate text-lg font-semibold text-highlighted after:absolute after:inset-0 after:rounded-xl focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-primary"
                    >
                        {{ exam.title }}
                    </RouterLink>
                    <UBadge
                        v-if="exam.mode === 'variants'"
                        :label="t('exams.variantsBadge')"
                        color="neutral"
                        variant="subtle"
                        size="sm"
                    />
                    <EvaluationBadge v-if="exam.is_evaluation" size="sm" />
                    <UBadge
                        v-if="exam.archived_at"
                        :label="t('common.archivedBadge')"
                        color="neutral"
                        variant="subtle"
                        size="sm"
                        data-archived
                    />
                    <UDropdownMenu v-if="actions.length > 0" :items="actions">
                        <UButton
                            icon="i-lucide-ellipsis-vertical"
                            color="neutral"
                            variant="ghost"
                            size="sm"
                            class="relative z-10 -me-2 ms-auto"
                            :aria-label="t('common.actions')"
                        />
                    </UDropdownMenu>
                </div>
                <p class="flex items-center gap-2 text-sm text-muted">
                    <span class="shrink-0">{{ format.date(exam.exam_date) }}</span>
                    <span aria-hidden="true">·</span>
                    <span class="truncate font-mono">{{ exam.exam_code }}</span>
                </p>
                <div class="mt-1 flex min-h-6 items-center justify-between gap-3">
                    <ReadinessHint v-if="exam.status === 'setup'" :exam="exam" />
                    <div v-else class="flex min-w-0 items-center gap-3">
                        <UBadge
                            :label="t(`exams.states.${statusLook(exam).key}`)"
                            :color="statusLook(exam).color"
                            variant="subtle"
                        />
                        <!-- While the scans come in: what grading still needs, if anything. -->
                        <ReadinessHint :exam="exam" />
                    </div>
                    <!-- The whole card opens it: the arrow only shows on hover. -->
                    <UIcon
                        name="i-lucide-arrow-right"
                        class="ms-auto size-4 shrink-0 text-muted opacity-0 transition group-hover:translate-x-0.5 group-hover:opacity-100"
                        aria-hidden="true"
                    />
                </div>
            </div>
        </article>
    </UContextMenu>
</template>
