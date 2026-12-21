<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { deleteModules, fetchModules, type Module, type ModuleSummary } from "@/api/modules";
import ModuleModal from "@/components/ModuleModal.vue";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

const modules = useResource(fetchModules);
/** Modules waiting to be deleted (Undo still possible) are hidden. */
const rows = computed<ModuleSummary[]>(() =>
    (modules.data.value ?? []).filter((m) => !undo.isPending("module", m.id)),
);

/** Checked rows, by module id. Only unused modules can be checked (and deleted). */
const selection = ref<Record<string, boolean>>({});
const selectedIds = computed<number[]>(() =>
    rows.value.filter((m) => selection.value[String(m.id)]).map((m) => m.id),
);

const columns = computed<TableColumn<ModuleSummary>[]>(() => [
    { id: "select" },
    { accessorKey: "code", header: t("modules.code") },
    { accessorKey: "name", header: t("modules.name") },
    { accessorKey: "course_count", header: t("modules.courses") },
    { id: "actions" },
]);

async function openModuleModal(module?: Module): Promise<void> {
    const modal = overlay.create(ModuleModal, { destroyOnClose: true });
    const saved: Module | undefined = await modal.open({ module }).result;
    if (saved) {
        toast.add({ title: t("modules.saved", { code: saved.code }), icon: "i-lucide-check" });
        await modules.reload();
    }
}

async function remove(ids: number[]): Promise<void> {
    const codes: string = rows.value
        .filter((m) => ids.includes(m.id))
        .map((m) => m.code)
        .join(", ");
    await undo.deleteLater({
        kind: "module",
        ids,
        confirm: {
            title: t("modules.confirmTitle", ids.length),
            description: t("modules.confirmText", { codes }),
            confirmLabel: t("modules.confirmButton", ids.length),
        },
        done: t("modules.deleted", ids.length),
        run: deleteModules,
        after: modules.reload,
    });
    selection.value = {};
}

function rowActions(module: ModuleSummary): DropdownMenuItem[] {
    const inUse = module.course_count > 0;
    return [
        {
            label: t("common.edit"),
            icon: "i-lucide-pencil",
            onSelect: () => void openModuleModal(module),
        },
        {
            label: inUse ? t("modules.inUse") : t("common.delete"),
            icon: "i-lucide-trash-2",
            color: "error",
            disabled: inUse,
            onSelect: () => void remove([module.id]),
        },
    ];
}
</script>

<template>
    <UDashboardPanel>
        <template #header>
            <UDashboardNavbar :title="t('nav.modules')">
                <template #right>
                    <UButton
                        v-if="selectedIds.length > 0"
                        icon="i-lucide-trash-2"
                        color="error"
                        variant="outline"
                        :label="t('modules.deleteSelected', { n: selectedIds.length })"
                        @click="remove(selectedIds)"
                    />
                    <UButton
                        icon="i-lucide-plus"
                        :label="t('modules.new')"
                        @click="openModuleModal()"
                    />
                </template>
            </UDashboardNavbar>
        </template>

        <template #body>
            <UAlert
                v-if="modules.error.value"
                color="error"
                variant="subtle"
                :title="errorMessage(modules.error.value)"
                :actions="[{ label: t('common.retry'), onClick: () => void modules.reload() }]"
            />
            <UTable
                v-else
                v-model:row-selection="selection"
                :data="rows"
                :columns="columns"
                :get-row-id="(row: ModuleSummary) => String(row.id)"
                :row-selection-options="{
                    enableRowSelection: (row) => row.original.course_count === 0,
                }"
                :loading="modules.loading.value"
                :empty="t('modules.empty')"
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
                    <UTooltip :text="t('modules.inUse')" :disabled="row.getCanSelect()">
                        <UCheckbox
                            :model-value="row.getIsSelected()"
                            :disabled="!row.getCanSelect()"
                            :aria-label="t('common.selectRow')"
                            @update:model-value="(value) => row.toggleSelected(!!value)"
                        />
                    </UTooltip>
                </template>
                <template #code-cell="{ row }">
                    <span class="font-medium">{{ row.original.code }}</span>
                </template>
                <template #name-cell="{ row }">
                    <span class="text-sm text-muted">{{ row.original.name }}</span>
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
