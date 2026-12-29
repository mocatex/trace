<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import { leaveClass, rejoinClass, removeStudents, type Student } from "@/api/students";
import ImportStudentsModal from "@/components/ImportStudentsModal.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import StudentModal from "@/components/StudentModal.vue";
import StudentPanel from "@/components/StudentPanel.vue";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";

/**
 * The students of a class (class page): a Finder-style table, sorted by last name.
 * Students who left stay in place, greyed out. Double-click opens the student panel. `reload` loads the class again after a change.
 */
const props = defineProps<{
    classId: number;
    students: Student[];
    archived: boolean;
    reload: () => Promise<void>;
}>();

const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

/** Students waiting to be removed (Undo still possible) are hidden. */
const rows = computed<Student[]>(() => undo.withoutPending("student", props.students));
const leftCount = computed<number>(() => rows.value.filter((s) => s.left_at).length);
const selection = useSelection(() => rows.value.map((s) => s.id));
const selectedRows = computed<Student[]>(() =>
    rows.value.filter((s) => selection.selected.value.includes(s.id)),
);
/** For the buttons: how many of the selected students each change would affect. */
const selectedActive = computed<number>(() => selectedRows.value.filter((s) => !s.left_at).length);
const selectedLeft = computed<number>(() => selectedRows.value.length - selectedActive.value);

const columns = computed<TableColumn<Student>[]>(() => [
    { accessorKey: "last_name", header: t("students.lastName") },
    { accessorKey: "first_name", header: t("students.firstName") },
]);

function rowClass(student: Student): string {
    return student.left_at ? "opacity-55" : "";
}

/** The student in the panel, and whether it opens with the name's form. */
const shown = ref<number>();
const editing = ref<boolean>(false);
function openPanel(student: Student | undefined, edit = false): void {
    editing.value = edit;
    shown.value = student?.id;
}

async function openStudentModal(): Promise<void> {
    const modal = overlay.create(StudentModal, { destroyOnClose: true });
    const saved: number | undefined = await modal.open({ classId: props.classId }).result;
    if (saved) {
        toast.add({ title: t("students.added", saved), icon: "i-lucide-check" });
        await props.reload();
    }
}

async function openImport(): Promise<void> {
    const modal = overlay.create(ImportStudentsModal, { destroyOnClose: true });
    const created: number | undefined = await modal.open({ classId: props.classId }).result;
    if (created !== undefined) {
        toast.add({ title: t("students.added", created), icon: "i-lucide-check" });
        await props.reload();
    }
}

/** Mark as left, or back: only the students not in that state already, so Undo reverses
 * exactly this change. Reversible, so no confirm dialog. */
async function setLeft(selected: Student[], left: boolean): Promise<void> {
    const ids: number[] = selected.filter((s) => Boolean(s.left_at) !== left).map((s) => s.id);
    if (ids.length === 0 || props.archived) {
        return;
    }
    const [run, reverse] = left ? [leaveClass, rejoinClass] : [rejoinClass, leaveClass];
    await undo.changeNow({
        done: t(left ? "students.leftDone" : "students.rejoinedDone", ids.length),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: props.reload,
    });
}

async function remove(selected: Student[]): Promise<void> {
    if (props.archived) {
        toast.add({ title: t("errors.class_archived"), color: "error", icon: "i-lucide-ban" });
        return;
    }
    const ids: number[] = selected.map((s) => s.id);
    await undo.deleteLater({
        kind: "student",
        ids,
        confirm: {
            title: t("students.confirmTitle", ids.length),
            description: t("students.confirmText", {
                names: selected.map((s) => `${s.first_name} ${s.last_name}`).join(", "),
            }),
            confirmLabel: t("students.confirmButton", ids.length),
        },
        done: t("students.removed", ids.length),
        run: removeStudents,
        after: props.reload,
    });
}

/** The menu for the selected students (right-click and ⋮); with none selected, for the list.
 * In an archived class everything is shown, but disabled. */
function actions(selected: Student[]): DropdownMenuItem[][] {
    const locked: boolean = props.archived;
    if (selected.length === 0) {
        return [
            [
                {
                    label: t("students.add"),
                    icon: "i-lucide-user-plus",
                    disabled: locked,
                    onSelect: () => void openStudentModal(),
                },
                {
                    label: t("students.import"),
                    icon: "i-lucide-clipboard-paste",
                    disabled: locked,
                    onSelect: () => void openImport(),
                },
            ],
        ];
    }
    const n: number = selected.length;
    const [first] = selected;
    const anyActive: boolean = selected.some((s) => !s.left_at);
    const anyLeft: boolean = selected.some((s) => s.left_at);
    return [
        [
            {
                label: t("common.open"),
                icon: "i-lucide-panel-right-open",
                disabled: n !== 1,
                onSelect: () => {
                    openPanel(first);
                },
            },
            {
                label: t("studentPanel.edit"),
                icon: "i-lucide-pencil",
                disabled: locked || n !== 1,
                onSelect: () => {
                    openPanel(first, true);
                },
            },
        ],
        [
            ...(anyActive
                ? [
                      {
                          label: t("students.markLeft"),
                          icon: "i-lucide-log-out",
                          disabled: locked,
                          onSelect: () => void setLeft(selected, true),
                      },
                  ]
                : []),
            ...(anyLeft
                ? [
                      {
                          label: t("students.markRejoined"),
                          icon: "i-lucide-log-in",
                          disabled: locked,
                          onSelect: () => void setLeft(selected, false),
                      },
                  ]
                : []),
        ],
        [
            {
                label: n === 1 ? t("students.remove") : t("students.removeN", { n }),
                icon: "i-lucide-trash-2",
                color: "error" as const,
                disabled: locked,
                onSelect: () => void remove(selected),
            },
        ],
    ];
}
</script>

<template>
    <section class="flex flex-col gap-3">
        <div class="flex min-h-9 flex-wrap items-center justify-between gap-3">
            <div class="flex items-baseline gap-3">
                <SectionTitle :count="rows.length - leftCount">
                    {{ t("classes.students") }}
                </SectionTitle>
                <span v-if="leftCount" class="text-sm text-muted">
                    {{ t("students.leftCount", leftCount) }}
                </span>
            </div>
            <div class="flex flex-wrap items-center gap-2">
                <template v-if="selectedRows.length && !archived">
                    <UButton
                        v-if="selectedActive"
                        icon="i-lucide-log-out"
                        color="neutral"
                        variant="outline"
                        :label="t('students.markLeftN', { n: selectedActive })"
                        @click="setLeft(selectedRows, true)"
                    />
                    <UButton
                        v-if="selectedLeft"
                        icon="i-lucide-log-in"
                        color="neutral"
                        variant="outline"
                        :label="t('students.markRejoinedN', { n: selectedLeft })"
                        @click="setLeft(selectedRows, false)"
                    />
                    <UButton
                        icon="i-lucide-trash-2"
                        color="error"
                        variant="outline"
                        :label="t('students.removeN', { n: selectedRows.length })"
                        @click="remove(selectedRows)"
                    />
                    <USeparator orientation="vertical" class="mx-1 h-6" />
                </template>
                <template v-if="!archived">
                    <UButton
                        icon="i-lucide-clipboard-paste"
                        color="neutral"
                        variant="outline"
                        :label="t('students.import')"
                        @click="openImport"
                    />
                    <UButton
                        icon="i-lucide-user-plus"
                        :label="t('students.add')"
                        @click="openStudentModal()"
                    />
                </template>
            </div>
        </div>
        <SelectableTable
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :row-class="rowClass"
            :empty="t('students.empty')"
            @open="(student) => openPanel(student)"
            @delete="remove"
        >
            <template #last_name-cell="{ row }">
                <span class="flex items-center gap-2">
                    <span class="font-medium text-highlighted">{{ row.original.last_name }}</span>
                    <UBadge
                        v-if="row.original.left_at"
                        :label="t('students.leftBadge')"
                        color="neutral"
                        variant="subtle"
                        size="sm"
                    />
                </span>
            </template>
        </SelectableTable>
        <StudentPanel
            v-model="shown"
            v-model:editing="editing"
            :order="rows.map((s) => s.id)"
            @changed="reload"
        />
    </section>
</template>
