<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { fetchExams, type ExamSummary } from "@/api/exams";
import AppPage from "@/components/AppPage.vue";
import ArchiveSwitch from "@/components/ArchiveSwitch.vue";
import EvaluationBadge from "@/components/EvaluationBadge.vue";
import KindRef from "@/components/KindRef.vue";
import PageHeader from "@/components/PageHeader.vue";
import ReadinessHint from "@/components/ReadinessHint.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import SelectionButtons from "@/components/SelectionButtons.vue";
import { useArchivableList } from "@/composables/useArchivableList";
import { useExamActions } from "@/composables/useExamActions";
import { useFormat } from "@/composables/useFormat";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { courseArchived, statusLook } from "@/examState";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

/** All exams at a glance, newest first; archived ones and those of archived classes behind the
 * switch. */
const { t } = useI18n();
const format = useFormat();
const router = useRouter();
const undo = useUndo();

const exams = useArchivableList(fetchExams);
const { openExamModal, openExamFileModal, setArchived, removeExams, menu } = useExamActions(
    exams.reload,
);
const tab = exams.tab;

/** Exams waiting to be deleted (Undo still possible) are hidden. */
function visible(list: ExamSummary[] | undefined): ExamSummary[] {
    return undo.withoutPending("exam", list ?? []);
}
function count(list: ExamSummary[] | undefined): number | undefined {
    return list && visible(list).length;
}

const rows = computed<ExamSummary[]>(() => visible(exams.rows.value));
const selection = useSelection(() => rows.value.map((e) => e.id));
const selectedRows = computed<ExamSummary[]>(() =>
    rows.value.filter((e) => selection.selected.value.includes(e.id)),
);

watch(tab, () => {
    selection.clear();
});

const columns = computed<TableColumn<ExamSummary>[]>(() => [
    { id: "date", header: t("exams.date") },
    { id: "title", header: t("exams.title") },
    { id: "course", header: t("exams.course") },
    { id: "status", header: t("exams.statusColumn") },
]);

function open(exam: ExamSummary): void {
    void router.push(paths.exam(exam.id));
}

function actions(selected: ExamSummary[]): DropdownMenuItem[][] {
    if (selected.length === 0) {
        return tab.value === "archived"
            ? []
            : [
                  [
                      {
                          label: t("exams.new"),
                          icon: "i-lucide-plus",
                          onSelect: () => void openExamModal(),
                      },
                  ],
              ];
    }
    return menu(selected, { onCoursePage: false, readOnly: false });
}
</script>

<template>
    <AppPage>
        <PageHeader kind="exam" :title="t('nav.exams')">
            <template #actions>
                <UButton
                    icon="i-lucide-file-input"
                    color="neutral"
                    variant="outline"
                    :label="t('examFile.importButton')"
                    data-import-exam-file
                    @click="openExamFileModal()"
                />
                <UButton icon="i-lucide-plus" :label="t('exams.new')" @click="openExamModal()" />
            </template>
        </PageHeader>

        <div class="flex flex-wrap items-center justify-between gap-3">
            <ArchiveSwitch
                v-model="tab"
                :active="count(exams.active.data.value)"
                :archived="count(exams.archived.data.value)"
            />
            <SelectionButtons
                :n="selectedRows.length"
                :archived="tab === 'archived'"
                :disabled="selectedRows.some((e) => courseArchived(e.course))"
                @archive="setArchived(selectedRows, tab === 'active')"
                @delete="removeExams(selectedRows)"
            />
        </div>

        <UAlert
            v-if="exams.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(exams.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void exams.reload() }]"
        />
        <SelectableTable
            v-else
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="exams.loading.value"
            :empty="tab === 'archived' ? t('exams.emptyArchived') : t('exams.empty')"
            kind="exam"
            @open="open"
            @delete="removeExams"
        >
            <template #date-cell="{ row }">
                <span class="whitespace-nowrap">
                    {{ format.date(row.original.exam_date) }}
                </span>
            </template>
            <template #title-cell="{ row }">
                <div class="flex min-w-0 flex-col">
                    <span class="truncate font-medium text-highlighted">{{
                        row.original.title
                    }}</span>
                    <span class="truncate font-mono text-sm text-muted">
                        {{ row.original.exam_code }}
                    </span>
                </div>
            </template>
            <template #course-cell="{ row }">
                <KindRef kind="course">
                    <span class="font-medium text-highlighted">
                        {{ row.original.course.module.code }} ·
                        {{ row.original.course.school_class.name }}
                    </span>
                    <UBadge :label="row.original.course.term" color="neutral" variant="subtle" />
                </KindRef>
            </template>
            <template #status-cell="{ row }">
                <div class="flex flex-wrap items-center gap-2">
                    <UBadge
                        :label="t(`exams.states.${statusLook(row.original).key}`)"
                        :color="statusLook(row.original).color"
                        variant="subtle"
                    />
                    <EvaluationBadge v-if="row.original.is_evaluation" />
                    <span
                        v-if="tab === 'archived' && !row.original.archived_at"
                        class="text-sm text-muted"
                        data-with-class
                        >{{ t("exams.withClass") }}</span
                    >
                    <ReadinessHint :exam="row.original" />
                </div>
            </template>
        </SelectableTable>
    </AppPage>
</template>
