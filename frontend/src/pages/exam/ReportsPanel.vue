<script setup lang="ts">
/**
 * The exam's student reports: the release (ReleaseCard), before it the teacher's own texts in
 * them, and a line per student: a preview at first, then the file to send, to tick off (one by
 * one, or all at once in the column's heading). Always with names: a report is for its student.
 * After the release a student can still write late: their report joins the others.
 */
import { computed, ref, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { fetchReports, reportFileUrl, type ReportCopy, type Reports } from "@/api/reports";
import LateExamButton from "@/components/LateExamButton.vue";
import LatePlans from "@/components/LatePlans.vue";
import NameButton from "@/components/NameButton.vue";
import ReleaseCard from "@/components/ReleaseCard.vue";
import ReportPreview from "@/components/ReportPreview.vue";
import ReportTextFields from "@/components/ReportTextFields.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import StudentPanel from "@/components/StudentPanel.vue";
import { useFormat } from "@/composables/useFormat";
import { useLateExams } from "@/composables/useLateExams";
import { useRelease } from "@/composables/useRelease";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { MARK_TEXT, markColor } from "@/markColors";

import { useExamOfPage } from "./examContext";

const props = defineProps<{ exam: Exam }>();

const { t, locale } = useI18n();
const format = useFormat();

const reports = useResource<Reports>(() => fetchReports(props.exam.id));
const several = computed<boolean>(
    () => reports.data.value?.copies.some((copy) => copy.variant !== null) ?? false,
);

function nameOf(copy: ReportCopy): string {
    return copy.student
        ? `${copy.student.last_name} ${copy.student.first_name}`
        : t("regions.copy", { n: copy.copy_number });
}

const copies = computed<ReportCopy[]>(() =>
    (reports.data.value?.copies ?? []).toSorted((a, b) =>
        nameOf(a).localeCompare(nameOf(b), locale.value),
    ),
);

/** The student in the panel. */
const student = ref<number>();

/** The copies whose report is out; during a late exam not all of them. */
const out = computed<ReportCopy[]>(() => copies.value.filter((copy) => copy.report !== null));
const released = computed<boolean>(() => out.value.length > 0);
/** Previews are made from the review's results. */
const inReview = computed<boolean>(() => props.exam.status === "review");
const canOpen = (copy: ReportCopy): boolean => copy.report !== null || inReview.value;
const readOnly = computed<boolean>(
    () => props.exam.status === "final" || courseArchived(props.exam.course),
);
/** Whether the review is done may have changed since the exam was loaded (a job has ended). */
const { reload: reloadExam } = useExamOfPage();
if (props.exam.status === "review") {
    void reloadExam();
}
const { busy, release, takeBack, changeDeadline, markSent, markAllSent } = useRelease(
    () => props.exam.id,
    (found) => (reports.data.value = found),
    reloadExam,
);

/** The teacher's texts are saved while typing: anything still on its way goes first. */
const fields = useTemplateRef("fields");
async function releaseAll(): Promise<void> {
    if ((await fields.value?.save()) !== false) {
        await release(copies.value.length - out.value.length);
    }
}

/** The heading's checkbox: ticked once all are sent, a dash while only some are. */
const allSent = computed<boolean | "indeterminate">(() => {
    const sent: number = out.value.filter((copy) => copy.report?.sent_at != null).length;
    return sent > 0 && sent < out.value.length ? "indeterminate" : sent > 0;
});

const late = useLateExams(() => props.exam, reloadExam);

const shown = ref<number>();
const items = computed(() =>
    copies.value
        .filter(canOpen)
        .map((c) => ({ copyId: c.copy_id, name: nameOf(c), released: c.report !== null })),
);

/** With the texts as they are typed, not as it was a moment ago. */
async function open(copyId: number): Promise<void> {
    await fields.value?.save();
    shown.value = copyId;
}
</script>

<template>
    <div class="flex flex-col gap-8">
        <UAlert
            v-if="reports.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(reports.error.value)"
        />
        <USkeleton v-else-if="!reports.data.value" class="h-64 w-full" />
        <template v-else>
            <p
                v-if="exam.status === 'final'"
                class="flex items-center gap-2 text-sm text-muted"
                data-final-hint
            >
                <UIcon name="i-lucide-info" class="size-4 shrink-0" />{{ t("reports.finalHint") }}
            </p>
            <ReleaseCard
                :exam-id="exam.id"
                :reports="reports.data.value"
                :can-release="inReview && out.length < copies.length"
                :review-done="exam.review_done"
                :released="exam.status === 'released'"
                :busy="busy"
                :read-only="readOnly"
                :name-of="nameOf"
                @release="releaseAll"
                @take-back="takeBack"
                @deadline="changeDeadline"
            />

            <ReportTextFields
                v-if="!released"
                ref="fields"
                :exam-id="exam.id"
                :texts="reports.data.value"
            />

            <LatePlans v-if="released" :exam="exam" :late="late" />

            <section class="flex flex-col gap-3">
                <div class="flex flex-wrap items-center justify-between gap-2">
                    <SectionTitle
                        :count="copies.length"
                        :info="released ? t('reports.sendInfo') : t('reports.listInfo')"
                        >{{ t("reports.list") }}</SectionTitle
                    >
                    <LateExamButton v-if="released" :late="late" variant="ghost" />
                </div>
                <div class="overflow-x-auto rounded-lg ring-1 ring-default">
                    <table class="w-full border-separate border-spacing-0 text-sm tabular-nums">
                        <thead>
                            <tr
                                class="*:border-b *:border-default *:bg-elevated *:px-3 *:py-2 *:font-medium"
                            >
                                <th class="text-start text-muted">
                                    {{ t("reviewTable.student") }}
                                </th>
                                <th v-if="several" class="text-start text-muted">
                                    {{ t("reports.variant") }}
                                </th>
                                <th class="text-end text-highlighted">
                                    {{ t("reviewTable.total") }}
                                </th>
                                <th class="text-end text-highlighted">
                                    {{ t("reviewTable.mark") }}
                                </th>
                                <th>
                                    <span class="sr-only">{{ t("reports.preview") }}</span>
                                </th>
                                <th v-if="released" class="w-px text-highlighted">
                                    <UCheckbox
                                        :model-value="allSent"
                                        :disabled="busy || readOnly"
                                        :label="t('reports.sent')"
                                        :aria-label="t('reports.sentToAll')"
                                        :title="t('reports.sentToAll')"
                                        :ui="{ label: 'whitespace-nowrap' }"
                                        data-sent-all
                                        @update:model-value="
                                            (sent) => void markAllSent(sent === true)
                                        "
                                    />
                                </th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr
                                v-for="(copy, index) in copies"
                                :key="copy.copy_id"
                                class="*:border-default *:px-3 *:py-2"
                                :class="{ '*:border-b': index < copies.length - 1 }"
                                :data-report="copy.copy_id"
                            >
                                <th class="text-start font-medium text-highlighted">
                                    <NameButton
                                        v-if="copy.student"
                                        :name="nameOf(copy)"
                                        @click="student = copy.student.id"
                                    />
                                    <template v-else>{{ nameOf(copy) }}</template>
                                </th>
                                <td v-if="several" class="text-muted">{{ copy.variant }}</td>
                                <td class="text-end whitespace-nowrap text-highlighted">
                                    <span v-if="copy.missing > 0" class="me-2 text-xs text-muted">{{
                                        t("reviewTable.missing", { n: copy.missing }, copy.missing)
                                    }}</span
                                    >{{ format.points(copy.points) }}
                                    <span class="text-muted"
                                        >/ {{ format.points(copy.max_points) }}</span
                                    >
                                </td>
                                <td class="text-end font-semibold text-highlighted">
                                    <span
                                        v-if="copy.mark !== null"
                                        class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center"
                                        :style="{
                                            backgroundColor: markColor(copy.mark),
                                            color: MARK_TEXT,
                                        }"
                                        >{{ copy.mark.toFixed(2) }}</span
                                    >
                                    <template v-else>–</template>
                                </td>
                                <td class="text-end whitespace-nowrap">
                                    <UButton
                                        v-if="canOpen(copy)"
                                        icon="i-lucide-eye"
                                        color="neutral"
                                        variant="ghost"
                                        size="sm"
                                        :label="t(copy.report ? 'reports.open' : 'reports.preview')"
                                        :aria-label="
                                            t(
                                                copy.report
                                                    ? 'reports.openOf'
                                                    : 'reports.previewOf',
                                                {
                                                    name: nameOf(copy),
                                                },
                                            )
                                        "
                                        :data-preview="copy.copy_id"
                                        @click="open(copy.copy_id)"
                                    />
                                    <UButton
                                        v-if="copy.report"
                                        icon="i-lucide-download"
                                        color="neutral"
                                        variant="ghost"
                                        size="sm"
                                        :label="t('reports.download')"
                                        :aria-label="
                                            t('reports.downloadOf', { name: nameOf(copy) })
                                        "
                                        :title="copy.report.file_name"
                                        :to="reportFileUrl(copy.copy_id)"
                                        external
                                        :data-download="copy.copy_id"
                                    />
                                </td>
                                <td v-if="released">
                                    <UCheckbox
                                        v-if="copy.report"
                                        :model-value="copy.report.sent_at !== null"
                                        :disabled="busy || readOnly"
                                        :aria-label="t('reports.sentTo', { name: nameOf(copy) })"
                                        :data-sent="copy.copy_id"
                                        @update:model-value="
                                            (sent) => void markSent(copy.copy_id, sent === true)
                                        "
                                    />
                                </td>
                            </tr>
                        </tbody>
                    </table>
                </div>
            </section>
            <ReportPreview v-model="shown" :reports="items" />
            <StudentPanel
                v-model="student"
                :order="copies.flatMap((copy) => copy.student?.id ?? [])"
                @changed="reports.reload"
            />
        </template>
    </div>
</template>
