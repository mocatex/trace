<script setup lang="ts">
/**
 * Where the exam's reports are, on top of the Reports step. In the review: whether it's done, and
 * the button to release (the class, later a late exam). Once reports are out: how many are sent,
 * all files at once, and for each release the deadline for contesting (and who has a report
 * without the current one).
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { reportsZipUrl, type Release, type ReportCopy, type Reports } from "@/api/reports";
import { useFormat } from "@/composables/useFormat";
import { paths } from "@/router/paths";

const props = defineProps<{
    examId: number;
    reports: Reports;
    /** Some copies have no report yet, and the exam is in the review. */
    canRelease: boolean;
    reviewDone: boolean;
    /** The exam is released: its last release can be taken back while none of it is sent. */
    released: boolean;
    /** The exam is finished: nobody can contest any more, so no deadlines. */
    final: boolean;
    busy: boolean;
    /** The exam's class or module is archived, or it's final. */
    readOnly: boolean;
    nameOf: (copy: ReportCopy) => string;
}>();
const emit = defineEmits<{ release: []; takeBack: []; deadline: [release: Release] }>();

const { t } = useI18n();
const format = useFormat();

const out = computed<ReportCopy[]>(() => props.reports.copies.filter((c) => c.report !== null));
const namesOf = (copies: ReportCopy[]): string[] => copies.map((copy) => props.nameOf(copy));
const isSent = ({ report }: ReportCopy): boolean => report?.sent_at != null;
const sent = computed<number>(() => out.value.filter(isSent).length);

interface Line {
    release: Release;
    /** Whose it is, once there are several: the class, then the late students by name. */
    whose: string;
    /** Who already has a report that says another deadline, or none. */
    outdated: string[];
}
const lines = computed<Line[]>(() =>
    props.reports.releases.map((release) => {
        const copies = out.value.filter((c) => c.report?.release === release.number);
        return {
            release,
            whose: release.number === 1 ? t("reports.class") : namesOf(copies).join(", "),
            outdated: namesOf(
                copies.filter((c) => isSent(c) && c.report?.file_deadline !== release.deadline),
            ),
        };
    }),
);
/** The text for what comes next; a late exam's says that only its report is new. */
const step = computed<string>(
    () => (props.reviewDone ? "ready" : "reviewOpen") + (lines.value.length > 0 ? "Late" : ""),
);
const last = computed<Release | undefined>(() => props.reports.releases.at(-1));
const canTakeBack = computed<boolean>(
    () =>
        props.released &&
        !props.readOnly &&
        !out.value.some((c) => c.report?.release === last.value?.number && isSent(c)),
);
</script>

<template>
    <section class="flex flex-col gap-4 rounded-xl p-5 ring-1 ring-default" data-release>
        <div v-if="canRelease" class="flex flex-wrap items-center gap-x-6 gap-y-3">
            <div class="flex min-w-64 flex-1 flex-col gap-1">
                <p class="text-lg font-semibold text-highlighted">{{ t(`reports.${step}`) }}</p>
                <p class="text-sm text-muted">{{ t(`reports.${step}Help`) }}</p>
            </div>
            <UButton
                v-if="reviewDone"
                size="lg"
                icon="i-lucide-send"
                :label="lines.length > 0 ? t('reports.releaseLate') : t('reports.release')"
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
        <USeparator v-if="canRelease && lines.length > 0" />
        <template v-if="lines.length > 0">
            <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
                <div class="flex min-w-64 flex-1 flex-col gap-2">
                    <p class="flex flex-wrap items-baseline gap-x-2 text-sm text-muted">
                        <span class="text-lg font-semibold text-highlighted" data-sent-progress>{{
                            sent === out.length
                                ? t("reports.allSent")
                                : t("reports.sentProgress", { n: sent, of: out.length })
                        }}</span>
                        <span v-if="last"
                            >·
                            {{
                                t("reports.releasedAt", { when: format.day(last.released_at) })
                            }}</span
                        >
                    </p>
                    <UProgress :model-value="sent" :max="out.length" size="sm" />
                </div>
                <div class="flex flex-wrap items-center gap-2">
                    <UButton
                        v-if="canTakeBack"
                        color="neutral"
                        variant="ghost"
                        icon="i-lucide-undo-2"
                        :label="t('reports.takeBack')"
                        :disabled="busy"
                        data-take-back
                        @click="emit('takeBack')"
                    />
                    <UButton
                        :color="canRelease || final ? 'neutral' : 'primary'"
                        :variant="canRelease || final ? 'outline' : 'solid'"
                        icon="i-lucide-download"
                        :label="t('reports.downloadAll')"
                        :to="reportsZipUrl(examId)"
                        external
                        data-download-all
                    />
                </div>
            </div>
            <div
                v-for="{ release, whose, outdated } in final ? [] : lines"
                :key="release.number"
                class="flex flex-col gap-1 text-sm"
                :data-deadline-of="release.number"
            >
                <div class="flex flex-wrap items-center gap-x-2 gap-y-1" data-deadline-line>
                    <UIcon name="i-lucide-calendar" class="size-4 shrink-0 text-muted" />
                    <span v-if="lines.length > 1" class="font-medium text-highlighted"
                        >{{ whose }}:</span
                    >
                    <span>{{
                        release.deadline === null
                            ? t("reports.noDeadline")
                            : t("reports.deadlineIs", { date: format.date(release.deadline) })
                    }}</span>
                    <UButton
                        v-if="!readOnly"
                        size="xs"
                        color="neutral"
                        variant="ghost"
                        :label="
                            release.deadline === null ? t('reports.setDeadline') : t('common.edit')
                        "
                        :disabled="busy"
                        data-change-deadline
                        @click="emit('deadline', release)"
                    />
                </div>
                <p
                    v-if="outdated.length > 0"
                    class="flex items-start gap-2 text-warning"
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
            </div>
        </template>
    </section>
</template>
