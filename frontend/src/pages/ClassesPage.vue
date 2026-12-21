<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import {
    archiveClasses,
    fetchClasses,
    unarchiveClasses,
    type ClassSummary,
    type SchoolClass,
} from "@/api/classes";
import { fetchCoursesOfClass } from "@/api/courses";
import AppPage from "@/components/AppPage.vue";
import ArchiveSwitch from "@/components/ArchiveSwitch.vue";
import ClassNameModal from "@/components/ClassNameModal.vue";
import CourseLinks from "@/components/CourseLinks.vue";
import PageHeader from "@/components/PageHeader.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useArchivableList } from "@/composables/useArchivableList";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

const { t, locale } = useI18n();
const router = useRouter();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

/** The active classes (default) or the archived ones; both loaded for the switch's counts. */
const classes = useArchivableList(fetchClasses);
const tab = classes.tab;
const rows = classes.rows;
const selection = useSelection(() => rows.value.map((c) => c.id));
const selectedRows = computed<ClassSummary[]>(() =>
    rows.value.filter((c) => selection.selected.value.includes(c.id)),
);

watch(tab, () => {
    selection.clear();
});

const columns = computed<TableColumn<ClassSummary>[]>(() => [
    { accessorKey: "name", header: t("classes.name") },
    { accessorKey: "student_count", header: t("classes.students") },
    { accessorKey: "course_count", header: t("classes.courses") },
    ...(tab.value === "archived"
        ? [{ accessorKey: "archived_at", header: t("common.archivedOn") }]
        : []),
]);

function open(schoolClass: ClassSummary): void {
    void router.push(`/classes/${String(schoolClass.id)}`);
}

async function openNameModal(schoolClass?: ClassSummary): Promise<void> {
    const modal = overlay.create(ClassNameModal, { destroyOnClose: true });
    const saved: SchoolClass | undefined = await modal.open({ schoolClass }).result;
    if (saved) {
        const key = schoolClass ? "classes.renamed" : "classes.created";
        toast.add({ title: t(key, { name: saved.name }), icon: "i-lucide-check" });
        await classes.reload();
    }
}

/** Archive or unarchive; reversible, so no confirm dialog, but an Undo button. */
async function setArchived(selected: ClassSummary[], archived: boolean): Promise<void> {
    const ids: number[] = selected.map((c) => c.id);
    const [run, reverse] = archived
        ? [archiveClasses, unarchiveClasses]
        : [unarchiveClasses, archiveClasses];
    await undo.changeNow({
        done: t(archived ? "classes.archived" : "classes.unarchived", ids.length),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: classes.reload,
    });
}

/** The menu for the selected classes (right-click and ⋮); with none selected, for the
 * list itself. Items that need exactly one class are disabled for several. */
function actions(selected: ClassSummary[]): DropdownMenuItem[][] {
    const [first] = selected;
    if (!first) {
        return [[{ label: t("classes.new"), icon: "i-lucide-plus", onSelect: newClass }]];
    }
    const one: boolean = selected.length === 1;
    const archived: boolean = tab.value === "archived";
    const n: number = selected.length;
    return [
        [
            {
                label: t("common.open"),
                icon: "i-lucide-folder-open",
                disabled: !one,
                onSelect: () => {
                    open(first);
                },
            },
            {
                label: t("classes.rename"),
                icon: "i-lucide-pencil",
                disabled: !one || archived, // archived classes are read-only
                onSelect: () => void openNameModal(first),
            },
        ],
        [
            archived
                ? {
                      label: one ? t("common.unarchive") : t("common.unarchiveN", { n }),
                      icon: "i-lucide-archive-restore",
                      onSelect: () => void setArchived(selected, false),
                  }
                : {
                      label: one ? t("common.archive") : t("common.archiveN", { n }),
                      icon: "i-lucide-archive",
                      onSelect: () => void setArchived(selected, true),
                  },
        ],
    ];
}

function newClass(): void {
    void openNameModal();
}

function formatDate(iso: string | null): string {
    return iso ? new Date(iso).toLocaleDateString(locale.value) : "";
}
</script>

<template>
    <AppPage>
        <PageHeader kind="class" :title="t('nav.classes')" :subtitle="t('classes.subtitle')">
            <template #actions>
                <UButton icon="i-lucide-plus" :label="t('classes.new')" @click="newClass" />
            </template>
        </PageHeader>

        <div class="flex flex-wrap items-center justify-between gap-3">
            <ArchiveSwitch
                v-model="tab"
                :active="classes.active.data.value?.length"
                :archived="classes.archived.data.value?.length"
            />
            <UButton
                v-if="selectedRows.length > 0"
                :icon="tab === 'active' ? 'i-lucide-archive' : 'i-lucide-archive-restore'"
                color="neutral"
                variant="outline"
                :label="
                    t(tab === 'active' ? 'common.archiveN' : 'common.unarchiveN', {
                        n: selectedRows.length,
                    })
                "
                @click="setArchived(selectedRows, tab === 'active')"
            />
        </div>

        <UAlert
            v-if="classes.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(classes.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void classes.reload() }]"
        />
        <SelectableTable
            v-else
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="classes.loading.value"
            :empty="tab === 'archived' ? t('classes.emptyArchived') : t('classes.empty')"
            kind="class"
            expandable
            @open="open"
        >
            <template #name-cell="{ row }">
                <span class="font-medium text-highlighted">{{ row.original.name }}</span>
            </template>
            <template #archived_at-cell="{ row }">
                {{ formatDate(row.original.archived_at) }}
            </template>
            <template #expanded="{ row }">
                <CourseLinks :load="() => fetchCoursesOfClass(row.original.id)" show="module" />
            </template>
        </SelectableTable>
    </AppPage>
</template>
