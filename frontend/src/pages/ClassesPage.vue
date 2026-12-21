<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import {
    archiveClasses,
    fetchClasses,
    unarchiveClasses,
    type ClassSummary,
    type SchoolClass,
} from "@/api/classes";
import ClassNameModal from "@/components/ClassNameModal.vue";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

const { t, locale } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

/** Which classes the list shows: the active ones (default) or the archived ones. */
const tab = ref<"active" | "archived">("active");
const classes = useResource(() => fetchClasses(tab.value === "archived"));

/** Checked rows, by class id (the table's row selection). */
const selection = ref<Record<string, boolean>>({});
const selectedIds = computed<number[]>(() =>
    (classes.data.value ?? []).filter((c) => selection.value[String(c.id)]).map((c) => c.id),
);

watch(tab, () => {
    selection.value = {};
    void classes.reload();
});

const columns = computed<TableColumn<ClassSummary>[]>(() => [
    { id: "select" },
    { accessorKey: "name", header: t("classes.name") },
    { accessorKey: "student_count", header: t("classes.students") },
    { accessorKey: "course_count", header: t("classes.courses") },
    ...(tab.value === "archived"
        ? [{ accessorKey: "archived_at", header: t("classes.archivedOn") }]
        : []),
    { id: "actions" },
]);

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
async function setArchived(ids: number[], archived: boolean): Promise<void> {
    const [run, reverse] = archived
        ? [archiveClasses, unarchiveClasses]
        : [unarchiveClasses, archiveClasses];
    await undo.changeNow({
        done: t(archived ? "classes.archived" : "classes.unarchived", ids.length),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: async () => {
            selection.value = {};
            await classes.reload();
        },
    });
}

function rowActions(schoolClass: ClassSummary): DropdownMenuItem[] {
    const archived = schoolClass.archived_at !== null;
    return [
        {
            label: t("classes.rename"),
            icon: "i-lucide-pencil",
            disabled: archived, // archived classes are read-only
            onSelect: () => void openNameModal(schoolClass),
        },
        {
            label: archived ? t("classes.unarchive") : t("classes.archive"),
            icon: archived ? "i-lucide-archive-restore" : "i-lucide-archive",
            onSelect: () => void setArchived([schoolClass.id], !archived),
        },
    ];
}

function formatDate(iso: string | null): string {
    return iso ? new Date(iso).toLocaleDateString(locale.value) : "";
}
</script>

<template>
    <UDashboardPanel>
        <template #header>
            <UDashboardNavbar :title="t('nav.classes')">
                <template #right>
                    <UButton
                        icon="i-lucide-plus"
                        :label="t('classes.new')"
                        @click="openNameModal()"
                    />
                </template>
            </UDashboardNavbar>
            <UDashboardToolbar>
                <UTabs
                    v-model="tab"
                    :items="[
                        { label: t('classes.active'), value: 'active' },
                        { label: t('classes.archivedTab'), value: 'archived' },
                    ]"
                    :content="false"
                    variant="link"
                />
                <template #right>
                    <UButton
                        v-if="selectedIds.length > 0 && tab === 'active'"
                        icon="i-lucide-archive"
                        color="neutral"
                        variant="outline"
                        :label="t('classes.archiveSelected', { n: selectedIds.length })"
                        @click="setArchived(selectedIds, true)"
                    />
                    <UButton
                        v-if="selectedIds.length > 0 && tab === 'archived'"
                        icon="i-lucide-archive-restore"
                        color="neutral"
                        variant="outline"
                        :label="t('classes.unarchiveSelected', { n: selectedIds.length })"
                        @click="setArchived(selectedIds, false)"
                    />
                </template>
            </UDashboardToolbar>
        </template>

        <template #body>
            <UAlert
                v-if="classes.error.value"
                color="error"
                variant="subtle"
                :title="errorMessage(classes.error.value)"
                :actions="[{ label: t('common.retry'), onClick: () => void classes.reload() }]"
            />
            <UTable
                v-else
                v-model:row-selection="selection"
                :data="classes.data.value ?? []"
                :columns="columns"
                :get-row-id="(row: ClassSummary) => String(row.id)"
                :loading="classes.loading.value"
                :empty="tab === 'archived' ? t('classes.emptyArchived') : t('classes.empty')"
            >
                <template #select-header="{ table }">
                    <UCheckbox
                        :model-value="
                            table.getIsSomePageRowsSelected()
                                ? 'indeterminate'
                                : table.getIsAllPageRowsSelected()
                        "
                        :aria-label="t('common.selectAll')"
                        @update:model-value="(value) => table.toggleAllPageRowsSelected(!!value)"
                    />
                </template>
                <template #select-cell="{ row }">
                    <UCheckbox
                        :model-value="row.getIsSelected()"
                        :aria-label="t('common.selectRow')"
                        @update:model-value="(value) => row.toggleSelected(!!value)"
                    />
                </template>
                <template #name-cell="{ row }">
                    <ULink :to="`/classes/${String(row.original.id)}`" class="font-medium">
                        {{ row.original.name }}
                    </ULink>
                </template>
                <template #archived_at-cell="{ row }">
                    {{ formatDate(row.original.archived_at) }}
                </template>
                <template #actions-cell="{ row }">
                    <div class="flex justify-end">
                        <UDropdownMenu :items="rowActions(row.original)">
                            <UButton
                                icon="i-lucide-ellipsis-vertical"
                                color="neutral"
                                variant="ghost"
                                :aria-label="t('common.actions')"
                            />
                        </UDropdownMenu>
                    </div>
                </template>
            </UTable>
        </template>
    </UDashboardPanel>
</template>
