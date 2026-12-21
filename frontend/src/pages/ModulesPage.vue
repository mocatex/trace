<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { fetchCoursesOfModule } from "@/api/courses";
import {
    archiveModules,
    deleteModules,
    fetchModules,
    unarchiveModules,
    type Module,
    type ModuleSummary,
} from "@/api/modules";
import AppPage from "@/components/AppPage.vue";
import ArchiveSwitch from "@/components/ArchiveSwitch.vue";
import CourseLinks from "@/components/CourseLinks.vue";
import ModuleModal from "@/components/ModuleModal.vue";
import PageHeader from "@/components/PageHeader.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useArchivableList } from "@/composables/useArchivableList";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

const { t } = useI18n();
const router = useRouter();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

/** The active modules (default) or the archived ones; both loaded for the switch's counts. */
const modules = useArchivableList(fetchModules);
const tab = modules.tab;
/** Modules waiting to be deleted (Undo still possible) are hidden. */
function visible(list: ModuleSummary[] | undefined): ModuleSummary[] {
    return (list ?? []).filter((m) => !undo.isPending("module", m.id));
}
function count(list: ModuleSummary[] | undefined): number | undefined {
    return list && visible(list).length;
}
const rows = computed<ModuleSummary[]>(() => visible(modules.rows.value));
const selection = useSelection(() => rows.value.map((m) => m.id));
const selectedRows = computed<ModuleSummary[]>(() =>
    rows.value.filter((m) => selection.selected.value.includes(m.id)),
);

watch(tab, () => {
    selection.clear();
});

const columns = computed<TableColumn<ModuleSummary>[]>(() => [
    { accessorKey: "code", header: t("modules.code") },
    { accessorKey: "name", header: t("modules.name") },
    { accessorKey: "course_count", header: t("modules.courses") },
]);

function open(module: ModuleSummary): void {
    void router.push(`/modules/${String(module.id)}`);
}

async function openModuleModal(module?: Module): Promise<void> {
    const modal = overlay.create(ModuleModal, { destroyOnClose: true });
    const saved: Module | undefined = await modal.open({ module }).result;
    if (saved) {
        toast.add({ title: t("modules.saved", { code: saved.code }), icon: "i-lucide-check" });
        await modules.reload();
    }
}

/** Archive or unarchive; reversible, so no confirm dialog, but an Undo button. */
async function setArchived(selected: ModuleSummary[], archived: boolean): Promise<void> {
    const ids: number[] = selected.map((m) => m.id);
    const [run, reverse] = archived
        ? [archiveModules, unarchiveModules]
        : [unarchiveModules, archiveModules];
    await undo.changeNow({
        done: t(archived ? "modules.archived" : "modules.unarchived", ids.length),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: modules.reload,
    });
}

/** Only unused modules can be deleted; otherwise say why, without asking first. */
async function remove(selected: ModuleSummary[]): Promise<void> {
    if (selected.some((m) => m.course_count > 0)) {
        toast.add({ title: t("errors.module_in_use"), color: "error", icon: "i-lucide-ban" });
        return;
    }
    const ids: number[] = selected.map((m) => m.id);
    await undo.deleteLater({
        kind: "module",
        ids,
        confirm: {
            title: t("modules.confirmTitle", ids.length),
            description: t("modules.confirmText", {
                codes: selected.map((m) => m.code).join(", "),
            }),
            confirmLabel: t("modules.confirmButton", ids.length),
        },
        done: t("modules.deleted", ids.length),
        run: deleteModules,
        after: modules.reload,
    });
}

/** The menu for the selected modules (right-click and ⋮); with none selected, for the
 * list itself. Items that need exactly one module are disabled for several. */
function actions(selected: ModuleSummary[]): DropdownMenuItem[][] {
    const [first] = selected;
    if (!first) {
        return [[{ label: t("modules.new"), icon: "i-lucide-plus", onSelect: newModule }]];
    }
    const one: boolean = selected.length === 1;
    const archived: boolean = tab.value === "archived";
    const inUse: boolean = selected.some((m) => m.course_count > 0);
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
                label: t("common.edit"),
                icon: "i-lucide-pencil",
                disabled: !one || archived, // archived modules are read-only
                onSelect: () => void openModuleModal(first),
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
                label: inUse
                    ? t("modules.inUse")
                    : one
                      ? t("common.delete")
                      : t("common.deleteN", { n }),
                icon: "i-lucide-trash-2",
                color: "error",
                disabled: inUse,
                onSelect: () => void remove(selected),
            },
        ],
    ];
}

function newModule(): void {
    void openModuleModal();
}
</script>

<template>
    <AppPage>
        <PageHeader kind="module" :title="t('nav.modules')" :subtitle="t('modules.subtitle')">
            <template #actions>
                <UButton icon="i-lucide-plus" :label="t('modules.new')" @click="newModule" />
            </template>
        </PageHeader>

        <div class="flex flex-wrap items-center justify-between gap-3">
            <ArchiveSwitch
                v-model="tab"
                :active="count(modules.active.data.value)"
                :archived="count(modules.archived.data.value)"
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
            v-if="modules.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(modules.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void modules.reload() }]"
        />
        <SelectableTable
            v-else
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="modules.loading.value"
            :empty="tab === 'archived' ? t('modules.emptyArchived') : t('modules.empty')"
            kind="module"
            expandable
            @open="open"
            @delete="remove"
        >
            <template #code-cell="{ row }">
                <span class="font-medium text-highlighted">{{ row.original.code }}</span>
            </template>
            <template #name-cell="{ row }">
                <span class="text-sm text-muted">{{ row.original.name }}</span>
            </template>
            <template #expanded="{ row }">
                <CourseLinks :load="() => fetchCoursesOfModule(row.original.id)" show="class" />
            </template>
        </SelectableTable>
    </AppPage>
</template>
