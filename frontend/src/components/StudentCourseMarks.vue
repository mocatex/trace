<script setup lang="ts">
/** A student's marks in one course, in the student panel: per exam the points, the mark, the
 * reports and what they contested; on top the module mark. */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { finalReportUrl } from "@/api/final";
import type { StudentCourse } from "@/api/gradebook";
import { reportUrl } from "@/api/reports";
import MarkBadge from "@/components/MarkBadge.vue";
import { useFormat } from "@/composables/useFormat";
import { paths } from "@/router/paths";

const props = defineProps<{ course: StudentCourse }>();

const { t } = useI18n();
const format = useFormat();

/** The module mark can still change as long as one of its marks can. */
const provisional = computed<boolean>(() =>
    props.course.exams.some(
        ({ exam, result }) => exam.weight > 0 && exam.state === "provisional" && result !== null,
    ),
);
const points = (value: number | null): string => (value === null ? "–" : format.points(value));
</script>

<template>
    <section class="overflow-hidden rounded-lg ring-1 ring-default" :data-course="course.id">
        <header
            class="flex items-center justify-between gap-3 border-b border-default bg-elevated px-4 py-2.5"
        >
            <RouterLink
                :to="paths.course(course.id)"
                class="font-medium text-highlighted hover:text-primary"
                >{{ course.module_code }}
                <span class="font-normal text-muted">· {{ course.term }}</span></RouterLink
            >
            <span class="flex items-center gap-2 text-xs text-muted tabular-nums" data-module>
                <span v-if="course.missing > 0" class="text-warning">{{
                    t("reviewTable.missing", { n: course.missing }, course.missing)
                }}</span>
                <template v-if="course.module">
                    {{ t("gradebook.module") }} {{ course.module.average.toFixed(2) }}
                    <MarkBadge
                        :mark="course.module.mark"
                        :digits="1"
                        :provisional="provisional"
                        class="text-sm"
                    />
                </template>
            </span>
        </header>
        <ul class="divide-y divide-default">
            <li
                v-for="{ exam, result } in course.exams"
                :key="exam.id"
                class="flex flex-col gap-2 px-4 py-3"
                :data-exam="exam.id"
            >
                <div class="flex items-center justify-between gap-3">
                    <div class="min-w-0">
                        <RouterLink
                            :to="paths.exam(exam.id)"
                            class="block truncate text-highlighted hover:text-primary"
                            >{{ exam.title }}</RouterLink
                        >
                        <span class="text-xs text-muted"
                            >{{ format.date(exam.exam_date)
                            }}<template v-if="exam.weight !== 1">
                                · × {{ format.points(exam.weight) }}</template
                            ></span
                        >
                    </div>
                    <span
                        v-if="result"
                        class="flex shrink-0 items-center gap-3 text-sm tabular-nums"
                        data-result
                    >
                        <span class="text-muted"
                            >{{ format.points(result.points) }} /
                            {{ format.points(result.max_points) }}</span
                        >
                        <MarkBadge
                            v-if="result.mark !== null"
                            :mark="result.mark"
                            :provisional="exam.state === 'provisional'"
                        />
                    </span>
                    <span v-else class="shrink-0 text-sm text-muted" data-no-mark>{{
                        t(exam.state === "open" ? "studentPanel.open" : "studentPanel.absent")
                    }}</span>
                </div>
                <div v-if="result" class="-ms-2 flex flex-wrap items-center gap-1">
                    <UButton
                        icon="i-lucide-file-text"
                        color="neutral"
                        variant="ghost"
                        size="xs"
                        :label="t('studentPanel.report')"
                        :to="reportUrl(result.copy_id)"
                        external
                        target="_blank"
                        data-report
                    />
                    <UButton
                        v-if="result.final_report"
                        icon="i-lucide-file-check"
                        color="neutral"
                        variant="ghost"
                        size="xs"
                        :label="t('studentPanel.finalReport')"
                        :to="finalReportUrl(result.copy_id)"
                        external
                        target="_blank"
                        data-final-report
                    />
                    <UButton
                        v-if="result.contested_open > 0"
                        icon="i-lucide-message-square-warning"
                        color="warning"
                        variant="ghost"
                        size="xs"
                        :label="
                            t(
                                'studentPanel.contestedOpen',
                                { n: result.contested_open },
                                result.contested_open,
                            )
                        "
                        :to="paths.exam(exam.id, 'contested')"
                        data-contested-open
                    />
                </div>
                <ul v-if="result && result.contested.length > 0" class="flex flex-col gap-1.5">
                    <li
                        v-for="item in result.contested"
                        :key="item.label"
                        class="flex items-start justify-between gap-3 text-sm"
                        data-contested
                    >
                        <span class="flex min-w-0 items-start gap-1.5">
                            <UIcon
                                name="i-lucide-message-square-warning"
                                class="mt-0.5 size-3.5 shrink-0 text-primary"
                                :title="t('final.contested')"
                            />
                            <span class="min-w-0"
                                >{{ t("contested.exercise", { label: item.label }) }}:
                                <span class="wrap-break-word text-muted">{{
                                    item.reason
                                }}</span></span
                            >
                        </span>
                        <span class="shrink-0 tabular-nums"
                            >{{ points(item.before) }} → {{ points(item.after) }}</span
                        >
                    </li>
                </ul>
            </li>
        </ul>
    </section>
</template>
