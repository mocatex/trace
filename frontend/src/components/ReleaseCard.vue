<script setup lang="ts">
/**
 * Where the exam's reports are, on top of the Reports step. Before the release: whether the
 * review is done, and the button. After it: how many are sent, the deadline for contesting (and
 * who has a report without the current one), and all files at once.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { reportsZipUrl, type ReportCopy, type Reports } from "@/api/reports";
import { useFormat } from "@/composables/useFormat";
import { paths } from "@/router/paths";

const props = defineProps<{
    examId: number;
    reports: Reports;
    reviewDone: boolean;
    busy: boolean;
    /** The exam's class or module is archived, or it's final. */
    readOnly: boolean;
    nameOf: (copy: ReportCopy) => string;
}>();
const emit = defineEmits<{ release: []; takeBack: []; deadline: [] }>();

const { t } = useI18n();
const format = useFormat();

const sent = computed<number>(
    () => props.reports.copies.filter((c) => c.report?.sent_at != null).length,
);
/** Who already has a report that says another deadline, or none. */
const outdated = computed<string[]>(() =>
    props.reports.copies
        .filter(
            ({ report }) =>
                report?.sent_at != null && report.file_deadline !== props.reports.deadline,
        )
        .map(props.nameOf),
);
</script>

<template>
    <section class="flex flex-col gap-4 rounded-xl p-5 ring-1 ring-default" data-release>
        <div
            v-if="reports.released_at === null"
            class="flex flex-wrap items-center gap-x-6 gap-y-3"
        >
            <div class="flex min-w-64 flex-1 flex-col gap-1">
                <p class="text-lg font-semibold text-highlighted">
                    {{ reviewDone ? t("reports.ready") : t("reports.reviewOpen") }}
                </p>
                <p class="text-sm text-muted">
                    {{ reviewDone ? t("reports.readyHelp") : t("reports.reviewOpenHelp") }}
                </p>
            </div>
            <UButton
                v-if="reviewDone"
                size="lg"
                icon="i-lucide-send"
                :label="t('reports.release')"
                :loading="busy"
                :disabled="readOnly"
                data-release-button
                @click="emit('release')"
            />
            <UButton
                v-else
                color="neutral"
                variant="outline"
                icon="i-lucide-eye"
                :label="t('reports.toReview')"
                :to="paths.exam(examId, 'review')"
                data-to-review
            />
        </div>
        <template v-else>
            <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
                <div class="flex min-w-64 flex-1 flex-col gap-2">
                    <p class="flex flex-wrap items-baseline gap-x-2 text-sm text-muted">
                        <span class="text-lg font-semibold text-highlighted" data-sent-progress>{{
                            sent === reports.copies.length
                                ? t("reports.allSent")
                                : t("reports.sentProgress", { n: sent, of: reports.copies.length })
                        }}</span>
                        <span
                            >·
                            {{
                                t("reports.releasedAt", { when: format.day(reports.released_at) })
                            }}</span
                        >
                    </p>
                    <UProgress :model-value="sent" :max="reports.copies.length" size="sm" />
                </div>
                <div class="flex flex-wrap items-center gap-2">
                    <UButton
                        v-if="sent === 0 && !readOnly"
                        color="neutral"
                        variant="ghost"
                        icon="i-lucide-undo-2"
                        :label="t('reports.takeBack')"
                        :disabled="busy"
                        data-take-back
                        @click="emit('takeBack')"
                    />
                    <UButton
                        icon="i-lucide-download"
                        :label="t('reports.downloadAll')"
                        :to="reportsZipUrl(examId)"
                        external
                        data-download-all
                    />
                </div>
            </div>
            <div class="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm" data-deadline-line>
                <UIcon name="i-lucide-calendar" class="size-4 shrink-0 text-muted" />
                <span>{{
                    reports.deadline === null
                        ? t("reports.noDeadline")
                        : t("reports.deadlineIs", { date: format.date(reports.deadline) })
                }}</span>
                <UButton
                    v-if="!readOnly"
                    size="xs"
                    color="neutral"
                    variant="ghost"
                    :label="reports.deadline === null ? t('reports.setDeadline') : t('common.edit')"
                    :disabled="busy"
                    data-change-deadline
                    @click="emit('deadline')"
                />
            </div>
            <p
                v-if="outdated.length > 0"
                class="flex items-start gap-2 text-sm text-warning"
                data-outdated
            >
                <UIcon name="i-lucide-triangle-alert" class="mt-0.5 size-4 shrink-0" />
                {{
                    t(
                        "reports.otherDeadline",
                        { n: outdated.length, names: outdated.join(", ") },
                        outdated.length,
                    )
                }}
            </p>
        </template>
    </section>
</template>
