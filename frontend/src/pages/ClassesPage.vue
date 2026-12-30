<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { deleteClasses, fetchClasses, type ClassSummary, type SchoolClass } from "@/api/classes";
import { fetchCoursesOfClass } from "@/api/courses";
import AppPage from "@/components/AppPage.vue";
import ArchiveSwitch from "@/components/ArchiveSwitch.vue";
import ClassNameModal from "@/components/ClassNameModal.vue";
import CourseLinks from "@/components/CourseLinks.vue";
import FirstSteps from "@/components/FirstSteps.vue";
import PageHeader from "@/components/PageHeader.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useArchivableList } from "@/composables/useArchivableList";
import { useArchiving } from "@/composables/useArchiving";
import { useFormat } from "@/composables/useFormat";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

const { t } = useI18n();
const format = useFormat();
const router = useRouter();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

/** The active classes (default) or the archived ones; both loaded for the switch's counts. */
const classes = useArchivableList(fetchClasses);
const tab = classes.tab;

/** Classes waiting to be deleted (Undo still possible) are hidden. */
function visible(list: ClassSummary[] | undefined): ClassSummary[] {
    return undo.withoutPending("class", list ?? []);
}
function count(list: ClassSummary[] | undefined): number | undefined {
    return list && visible(list).length;
}

const rows = computed<ClassSummary[]>(() => visible(classes.rows.value));
const selection = useSelection(() => rows.value.map((c) => c.id));
const selectedRows = computed<ClassSummary[]>(() =>
    rows.value.filter((c) => selection.selected.value.includes(c.id)),
);

/** A new TRACE: no class yet, not even an archived one. */
const isNew = computed<boolean>(
    () => classes.active.data.value?.length === 0 && classes.archived.data.value?.length === 0,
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
    void router.push(paths.class(schoolClass.id));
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

const archiving = useArchiving("classes", classes.reload);

function setArchived(selected: ClassSummary[], archived: boolean): Promise<void> {
    return archiving(
        selected.map((c) => c.id),
        archived,
    );
}

/** "INF23a (22 students, 3 courses, 5 exams)" */
function withContents(c: ClassSummary): string {
    const contents: string[] = [
        t("trash.students", { n: c.student_count }, c.student_count),
        t("trash.courses", { n: c.course_count }, c.course_count),
        t("trash.exams", { n: c.exam_count }, c.exam_count),
    ];
    return `${c.name} (${contents.join(", ")})`;
}

/** To the trash, archived classes too: confirm, hide, then delete after the 10-second Undo. */
async function remove(selected: ClassSummary[]): Promise<void> {
    const ids: number[] = selected.map((c) => c.id);
    await undo.deleteLater({
        kind: "class",
        ids,
        confirm: {
            title: t("classes.confirmTitle", ids.length),
            description: t("classes.confirmText", { names: selected.map(withContents).join(", ") }),
            confirmLabel: t("classes.confirmButton", ids.length),
        },
        done: t("classes.deleted", ids.length),
        run: deleteClasses,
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
        [
            {
                label: one ? t("common.delete") : t("common.deleteN", { n }),
                icon: "i-lucide-trash-2",
                color: "error",
                onSelect: () => void remove(selected),
            },
        ],
    ];
}

function newClass(): void {
    void openNameModal();
}
</script>

<template>
    <AppPage>
        <PageHeader kind="class" :title="t('nav.classes')">
            <template #actions>
                <UButton
                    v-if="!isNew"
                    icon="i-lucide-plus"
                    :label="t('classes.new')"
                    @click="newClass"
                />
            </template>
        </PageHeader>

        <FirstSteps v-if="isNew" @new-class="newClass" />
        <div v-else class="flex flex-wrap items-center justify-between gap-3">
            <ArchiveSwitch
                v-model="tab"
                :active="count(classes.active.data.value)"
                :archived="count(classes.archived.data.value)"
            />
            <div v-if="selectedRows.length > 0" class="flex flex-wrap gap-2">
                <UButton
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
                <UButton
                    icon="i-lucide-trash-2"
                    color="error"
                    variant="outline"
                    :label="t('common.deleteN', { n: selectedRows.length })"
                    @click="remove(selectedRows)"
                />
            </div>
        </div>

        <UAlert
            v-if="classes.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(classes.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void classes.reload() }]"
        />
        <SelectableTable
            v-else-if="!isNew"
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="classes.loading.value"
            :empty="tab === 'archived' ? t('classes.emptyArchived') : t('classes.empty')"
            kind="class"
            expandable
            @open="open"
            @delete="remove"
        >
            <template #name-cell="{ row }">
                <span class="font-medium text-highlighted">{{ row.original.name }}</span>
            </template>
            <template #archived_at-cell="{ row }">
                {{ row.original.archived_at ? format.day(row.original.archived_at) : "" }}
            </template>
            <template #expanded="{ row }">
                <CourseLinks :load="() => fetchCoursesOfClass(row.original.id)" show="module" />
            </template>
        </SelectableTable>
    </AppPage>
</template>
