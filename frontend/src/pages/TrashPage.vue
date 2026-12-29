<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import { deleteForGood, fetchTrash, restoreFromTrash, type TrashEntry } from "@/api/trash";
import AppPage from "@/components/AppPage.vue";
import KindIcon from "@/components/KindIcon.vue";
import PageHeader from "@/components/PageHeader.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { useSelection } from "@/composables/useSelection";
import { errorMessage } from "@/i18n";

/** Deleted classes and exams, the latest first: to restore, or to delete for good. */
const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();

const trash = useResource(fetchTrash);
const rows = computed<TrashEntry[]>(() => trash.data.value ?? []);
const selection = useSelection(() => rows.value.map((e) => e.id));
const selectedRows = computed<TrashEntry[]>(() =>
    rows.value.filter((e) => selection.selected.value.includes(e.id)),
);

const columns = computed<TableColumn<TrashEntry>[]>(() => [
    { id: "name", header: t("trash.name") },
    { id: "contents", header: t("trash.contents") },
    { id: "deleted", header: t("trash.deletedOn") },
]);

/** What went along: "22 students, 3 courses, 5 exams", or "22 copies". */
function contents(entry: TrashEntry): string {
    if (entry.kind === "exam") {
        return t("trash.copies", { n: entry.copies }, entry.copies);
    }
    return [
        t("trash.students", { n: entry.students }, entry.students),
        t("trash.courses", { n: entry.courses }, entry.courses),
        t("trash.exams", { n: entry.exams }, entry.exams),
    ].join(", ");
}

/** An exam comes back only into its class: once that is restored, or together with it. */
function restorable(selected: TrashEntry[]): boolean {
    const classes: Set<number | null> = new Set(
        selected.filter((e) => e.kind === "class").map((e) => e.id),
    );
    return selected.every((e) => e.class_entry_id === null || classes.has(e.class_entry_id));
}

/** Runs the request, says so, and shows the list as it is now (also after an error). */
async function change(run: () => Promise<void>, done: string): Promise<void> {
    try {
        await run();
        toast.add({ title: done, icon: "i-lucide-check" });
    } catch (error: unknown) {
        toast.add({
            title: errorMessage(error),
            color: "error",
            icon: "i-lucide-circle-alert",
        });
    }
    selection.clear();
    await trash.reload();
}

async function restore(selected: TrashEntry[]): Promise<void> {
    const ids: number[] = selected.map((e) => e.id);
    await change(() => restoreFromTrash(ids), t("trash.restored", { n: ids.length }, ids.length));
}

/** "INF23a: 22 students, 3 courses, 5 exams with 60 copies, and 1 exam deleted before" */
function loss(entry: TrashEntry): string {
    let text = `${entry.name}: ${contents(entry)}`;
    if (entry.exams_before > 0) {
        text += `, ${t("trash.examsBefore", { n: entry.exams_before }, entry.exams_before)}`;
    }
    if (entry.kind === "class" && entry.copies > 0) {
        text += ` (${t("trash.copies", { n: entry.copies }, entry.copies)})`;
    }
    return text;
}

const NAMED = 5;

async function remove(selected: TrashEntry[]): Promise<void> {
    const n: number = selected.length;
    const named: string[] = selected.slice(0, NAMED).map(loss);
    if (n > NAMED) {
        named.push(t("trash.more", { n: n - NAMED }));
    }
    const sure: boolean = await confirm({
        title: t("trash.confirmTitle", { n, name: selected[0]?.name ?? "" }, n),
        description: t("trash.confirmText", { items: named.join("; ") }),
        confirmLabel: t("trash.forGood"),
    });
    if (sure) {
        const ids: number[] = selected.map((e) => e.id);
        await change(() => deleteForGood(ids), t("trash.gone", { n }, n));
    }
}

function actions(selected: TrashEntry[]): DropdownMenuItem[][] {
    if (selected.length === 0) {
        return [];
    }
    const possible: boolean = restorable(selected);
    return [
        [
            {
                label: possible ? t("trash.restore") : t("trash.classFirst"),
                icon: "i-lucide-undo-2",
                disabled: !possible,
                onSelect: () => void restore(selected),
            },
        ],
        [
            {
                label: t("trash.forGood"),
                icon: "i-lucide-trash-2",
                color: "error",
                onSelect: () => void remove(selected),
            },
        ],
    ];
}
</script>

<template>
    <AppPage>
        <PageHeader kind="trash" :title="t('nav.trash')">
            <template v-if="rows.length > 0" #actions>
                <template v-if="selectedRows.length > 0">
                    <UButton
                        icon="i-lucide-undo-2"
                        color="neutral"
                        variant="outline"
                        :label="t('trash.restore')"
                        :disabled="!restorable(selectedRows)"
                        :title="restorable(selectedRows) ? undefined : t('trash.classFirst')"
                        data-restore
                        @click="restore(selectedRows)"
                    />
                    <UButton
                        icon="i-lucide-trash-2"
                        color="error"
                        variant="outline"
                        :label="t('trash.forGood')"
                        data-delete
                        @click="remove(selectedRows)"
                    />
                </template>
                <UButton
                    v-else
                    icon="i-lucide-trash-2"
                    color="error"
                    variant="outline"
                    :label="t('trash.empty')"
                    data-empty
                    @click="remove(rows)"
                />
            </template>
        </PageHeader>

        <UAlert
            v-if="trash.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(trash.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void trash.reload() }]"
        />
        <SelectableTable
            v-else
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="trash.loading.value"
            :empty="t('trash.nothing')"
            @delete="remove"
        >
            <template #name-cell="{ row }">
                <div class="flex min-w-0 items-center gap-3">
                    <KindIcon :kind="row.original.kind" />
                    <div class="flex min-w-0 flex-col">
                        <span class="truncate font-medium text-highlighted">{{
                            row.original.name
                        }}</span>
                        <span v-if="row.original.course" class="truncate text-sm text-muted">
                            {{ row.original.course }} · {{ row.original.exam_code }}
                        </span>
                    </div>
                </div>
            </template>
            <template #contents-cell="{ row }">
                <span class="text-muted">{{ contents(row.original) }}</span>
                <p v-if="row.original.class_entry_id" class="text-sm text-dimmed" data-class-first>
                    {{ t("trash.classInTrash") }}
                </p>
            </template>
            <template #deleted-cell="{ row }">
                <span class="whitespace-nowrap">{{ format.moment(row.original.deleted_at) }}</span>
            </template>
        </SelectableTable>
    </AppPage>
</template>
