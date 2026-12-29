<script setup lang="ts">
/**
 * A finished exam (spec §4.9): everyone's points, total and mark, by name; the totals and the
 * marks can be copied into a spreadsheet. And the final reports: only those of students who
 * contested something say anything new, so only theirs are ticked off as sent.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import {
    fetchFinal,
    finalReportsZipUrl,
    finalReportUrl,
    reopenExam,
    setContestedSent,
    setFinalSent,
    type Final,
    type FinalCopy,
} from "@/api/final";
import NameButton from "@/components/NameButton.vue";
import ReportPreview from "@/components/ReportPreview.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import StudentPanel from "@/components/StudentPanel.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import {
    answerTo,
    columnText,
    exerciseLabels,
    finalRows,
    type Column,
    type FinalRow,
} from "@/finalTable";
import { errorMessage } from "@/i18n";
import { MARK_TEXT, markColor } from "@/markColors";

const props = defineProps<{ exam: Exam }>();
const emit = defineEmits<{ reopened: [] }>();

const { t, locale } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();

const final = useResource<Final>(() => fetchFinal(props.exam.id));
const readOnly = computed<boolean>(() => courseArchived(props.exam.course));

/** The student in the panel. */
const inPanel = ref<number>();
/** By name, like the copied columns; the absent too. */
const rows = computed<FinalRow[]>(() =>
    final.data.value ? finalRows(final.data.value, locale.value) : [],
);
const copies = computed<FinalCopy[]>(() => rows.value.flatMap((row) => row.copy ?? []));
const labels = computed<string[]>(() => exerciseLabels(copies.value));
const variants = computed<boolean>(() => copies.value.some((copy) => copy.variant !== null));

/** The maximum behind an exercise's label, where every variant has the same. */
function maxOf(label: string): string {
    const found = new Set(copies.value.flatMap((c) => answerTo(label, c)?.max_points ?? []));
    return found.size === 1 ? `/ ${format.points([...found][0] ?? 0)}` : "";
}
const nameOf = ({ student }: FinalRow): string => `${student.last_name} ${student.first_name}`;

// ---- Copying ----------------------------------------------------------------------------------

async function copyColumn(column: Column): Promise<void> {
    try {
        await navigator.clipboard.writeText(columnText(rows.value, column));
        toast.add({
            title: t(`final.copied.${column}`),
            color: "success",
            icon: "i-lucide-copy",
        });
    } catch {
        toast.add({
            title: t("final.copyFailed"),
            color: "error",
            icon: "i-lucide-circle-alert",
        });
    }
}

// ---- The reports, and opening the exam again --------------------------------------------------

const busy = ref<boolean>(false);
async function run(action: () => Promise<Final>): Promise<boolean> {
    if (busy.value) {
        return false;
    }
    busy.value = true;
    try {
        final.data.value = await action();
        return true;
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        return false;
    } finally {
        busy.value = false;
    }
}

const contested = computed<FinalCopy[]>(() => copies.value.filter((c) => c.contested));
/** The heading's checkbox: a dash while only some are sent. */
const allSent = computed<boolean | "indeterminate">(() => {
    const sent: number = contested.value.filter((c) => c.report.sent_at !== null).length;
    return sent > 0 && sent < contested.value.length ? "indeterminate" : sent > 0;
});

async function markSent(copy: FinalCopy | undefined, sent: boolean): Promise<void> {
    if (copy) {
        await run(() => setFinalSent(copy.copy_id, sent));
    }
}

async function reopen(): Promise<void> {
    const have: string[] = rows.value
        .filter((row) => row.copy && row.copy.report.sent_at !== null)
        .map(nameOf);
    const sure: boolean = await confirm({
        title: t("final.reopenTitle"),
        description: [
            t("final.reopenText"),
            ...(have.length > 0 ? [t("final.reopenSent", { names: have.join(", ") })] : []),
        ].join(" "),
        confirmLabel: t("final.reopen"),
    });
    if (sure && (await run(() => reopenExam(props.exam.id)))) {
        emit("reopened");
    }
}

const shown = ref<number>();
const previews = computed(() =>
    rows.value.flatMap((row) =>
        row.copy ? [{ copyId: row.copy.copy_id, name: nameOf(row), released: true }] : [],
    ),
);
</script>

<template>
    <UAlert
        v-if="final.error.value"
        color="error"
        variant="subtle"
        icon="i-lucide-circle-alert"
        :title="errorMessage(final.error.value)"
    />
    <USkeleton v-else-if="!final.data.value" class="h-64 w-full" />
    <section v-else class="flex flex-col gap-3" data-final>
        <div class="flex flex-wrap items-center justify-between gap-3">
            <SectionTitle :count="copies.length" :info="t('final.listInfo')">{{
                t("final.list")
            }}</SectionTitle>
            <div class="flex flex-wrap items-center gap-2">
                <UButton
                    v-if="!readOnly"
                    color="neutral"
                    variant="ghost"
                    icon="i-lucide-undo-2"
                    :label="t('final.reopen')"
                    :disabled="busy"
                    data-reopen
                    @click="reopen"
                />
                <UButton
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-download"
                    :label="t('final.downloadAll')"
                    :to="finalReportsZipUrl(exam.id)"
                    external
                    data-download-all
                />
            </div>
        </div>
        <div class="overflow-x-auto rounded-lg ring-1 ring-default">
            <table class="w-full border-separate border-spacing-0 text-sm tabular-nums">
                <thead>
                    <tr
                        class="*:border-b *:border-default *:bg-elevated *:px-3 *:py-2 *:font-medium"
                    >
                        <th class="sticky left-0 z-10 text-start text-muted">
                            {{ t("reviewTable.student") }}
                        </th>
                        <th v-if="variants" class="text-start text-muted">
                            {{ t("reports.variant") }}
                        </th>
                        <th
                            v-for="label in labels"
                            :key="label"
                            class="text-end whitespace-nowrap text-highlighted"
                        >
                            {{ label }}
                            <span class="font-normal text-muted">{{ maxOf(label) }}</span>
                        </th>
                        <th class="text-end whitespace-nowrap text-highlighted">
                            {{ t("reviewTable.total") }}
                            <UButton
                                icon="i-lucide-copy"
                                color="neutral"
                                variant="ghost"
                                size="xs"
                                :aria-label="t('final.copy.points')"
                                :title="t('final.copy.points')"
                                data-copy="points"
                                @click="copyColumn('points')"
                            />
                        </th>
                        <th class="text-end whitespace-nowrap text-highlighted">
                            {{ t("reviewTable.mark") }}
                            <UButton
                                icon="i-lucide-copy"
                                color="neutral"
                                variant="ghost"
                                size="xs"
                                :aria-label="t('final.copy.mark')"
                                :title="t('final.copy.mark')"
                                data-copy="mark"
                                @click="copyColumn('mark')"
                            />
                        </th>
                        <th>
                            <span class="sr-only">{{ t("final.report") }}</span>
                        </th>
                        <th v-if="contested.length > 0" class="w-px text-highlighted">
                            <UCheckbox
                                :model-value="allSent"
                                :disabled="busy || readOnly"
                                :label="t('reports.sent')"
                                :aria-label="t('final.sentToAll')"
                                :title="t('final.sentToAll')"
                                :ui="{ label: 'whitespace-nowrap' }"
                                data-sent-all
                                @update:model-value="
                                    (sent) =>
                                        void run(() => setContestedSent(exam.id, sent === true))
                                "
                            />
                        </th>
                    </tr>
                </thead>
                <tbody>
                    <tr
                        v-for="(row, index) in rows"
                        :key="row.student.id"
                        class="*:border-default *:px-3 *:py-2"
                        :class="{ '*:border-b': index < rows.length - 1 }"
                        :data-final-row="row.student.id"
                    >
                        <th
                            class="sticky left-0 z-10 bg-default text-start font-medium whitespace-nowrap"
                            :class="row.copy ? 'text-highlighted' : 'text-muted'"
                        >
                            <NameButton :name="nameOf(row)" @click="inPanel = row.student.id" />
                            <UBadge
                                v-if="row.copy?.contested"
                                :label="t('final.contested')"
                                color="neutral"
                                variant="subtle"
                                size="sm"
                                class="ms-1"
                            />
                        </th>
                        <td v-if="variants" class="text-muted">{{ row.copy?.variant }}</td>
                        <template v-if="row.copy">
                            <td
                                v-for="label in labels"
                                :key="label"
                                class="text-end whitespace-nowrap"
                            >
                                <span
                                    v-if="answerTo(label, row.copy)"
                                    class="inline-flex items-center gap-1.5"
                                >
                                    <UIcon
                                        v-if="answerTo(label, row.copy)?.vetoed"
                                        name="i-lucide-message-square-warning"
                                        class="size-3.5 text-primary"
                                        :title="t('reviewTable.cell.vetoed')"
                                    />{{ format.points(answerTo(label, row.copy)?.points ?? 0) }}
                                </span>
                            </td>
                            <td class="text-end whitespace-nowrap text-highlighted">
                                {{ format.points(row.copy.points) }}
                                <span class="text-muted"
                                    >/ {{ format.points(row.copy.max_points) }}</span
                                >
                            </td>
                            <td class="text-end font-semibold">
                                <span
                                    v-if="row.copy.mark !== null"
                                    class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center"
                                    :style="{
                                        backgroundColor: markColor(row.copy.mark),
                                        color: MARK_TEXT,
                                    }"
                                    >{{ row.copy.mark.toFixed(2) }}</span
                                >
                                <template v-else>–</template>
                            </td>
                            <td class="text-end whitespace-nowrap">
                                <UButton
                                    icon="i-lucide-eye"
                                    color="neutral"
                                    variant="ghost"
                                    size="sm"
                                    :aria-label="t('reports.openOf', { name: nameOf(row) })"
                                    :title="t('reports.open')"
                                    :data-open="row.copy.copy_id"
                                    @click="shown = row.copy.copy_id"
                                />
                                <UButton
                                    icon="i-lucide-download"
                                    color="neutral"
                                    variant="ghost"
                                    size="sm"
                                    :aria-label="t('reports.downloadOf', { name: nameOf(row) })"
                                    :title="row.copy.report.file_name"
                                    :to="`${finalReportUrl(row.copy.copy_id)}?download=true`"
                                    external
                                />
                            </td>
                            <td v-if="contested.length > 0">
                                <UCheckbox
                                    v-if="row.copy.contested"
                                    :model-value="row.copy.report.sent_at !== null"
                                    :disabled="busy || readOnly"
                                    :aria-label="t('reports.sentTo', { name: nameOf(row) })"
                                    :data-sent="row.copy.copy_id"
                                    @update:model-value="
                                        (sent) => void markSent(row.copy, sent === true)
                                    "
                                />
                            </td>
                        </template>
                        <td
                            v-else
                            class="text-end text-muted"
                            :colspan="labels.length + 3 + (contested.length > 0 ? 1 : 0)"
                        >
                            {{ t("final.absent") }}
                        </td>
                    </tr>
                </tbody>
            </table>
        </div>
        <ReportPreview v-model="shown" :reports="previews" final />
        <StudentPanel
            v-model="inPanel"
            :order="rows.map((row) => row.student.id)"
            @changed="final.reload"
        />
    </section>
</template>
