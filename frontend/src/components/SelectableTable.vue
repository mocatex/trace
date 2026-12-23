<script setup lang="ts" generic="T extends { id: number }">
/**
 * A table whose rows work like files in Finder: click selects, Cmd/Ctrl-click and
 * Shift-click select several, double-click or Enter opens, right-click or the ⋮ button
 * shows the actions for the selection, arrow keys move, Esc clears, Delete deletes.
 *
 * The page owns the selection (`useSelection`) and decides what the actions are; cells are
 * filled through the usual `#<column>-cell="{ row }"` slots, and `#expanded="{ row }"`
 * shows what's below an expanded row (with `expandable`). With `sortable`, rows can be
 * dragged by a grip at their start; the page gets the new order and saves it.
 */
import type { DropdownMenuItem, TableColumn, TableRow } from "@nuxt/ui";
import Sortable, { type SortableEvent } from "sortablejs";
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import KindIcon from "@/components/KindIcon.vue";
import type { Selection } from "@/composables/useSelection";
import type { Kind } from "@/kinds";
import { moved } from "@/lists";

const props = defineProps<{
    rows: T[];
    columns: TableColumn<T>[];
    selection: Selection;
    /** The actions for the selected rows, in groups. With none selected (a right-click
     * on empty space): actions for the list itself, e.g. "New", or none. Left out: no ⋮
     * column and no right-click menu. */
    actions?: (selected: T[]) => DropdownMenuItem[][];
    loading?: boolean;
    empty?: string;
    /** Each row gets a ▸ button that shows the `expanded` slot below it. */
    expandable?: boolean;
    /** What each row is: its icon tile in a narrow first column. */
    kind?: Kind;
    /** Extra classes for a row, e.g. to grey out students who left. */
    rowClass?: (row: T) => string;
    /** Rows can be dragged into a new order by a grip at their start (`reorder`). */
    sortable?: boolean;
}>();

const emit = defineEmits<{
    /** Double-click or Enter on a row. */
    open: [row: T];
    /** The Delete or Backspace key, with the selected rows. */
    delete: [rows: T[]];
    /** A row was dragged elsewhere: the ids of all rows in their new order. */
    reorder: [ids: number[]];
}>();

const slots = defineSlots<Record<string, (props: { row: TableRow<T> }) => unknown>>();

const { t } = useI18n();
const root = useTemplateRef<HTMLElement>("root");

/** The ▸, kind and ⋮ columns take only the space their content needs. */
const NARROW = { class: { th: "w-0", td: "w-0" } };
const NARROW_LEFT = { class: { th: "w-0 pe-0", td: "w-0 pe-0" } };
const allColumns = computed<TableColumn<T>[]>(() => [
    ...(props.sortable ? [{ id: "drag", meta: NARROW_LEFT }] : []),
    ...(props.expandable ? [{ id: "expand", meta: NARROW_LEFT }] : []),
    ...(props.kind ? [{ id: "kind", meta: NARROW_LEFT }] : []),
    ...props.columns,
    ...(props.actions ? [{ id: "actions", meta: NARROW }] : []),
]);
/** The page's cell slots, handed on to the table. */
const cellSlots = computed<string[]>(() =>
    Object.keys(slots).filter((name) => name.endsWith("-cell")),
);

const selectedRows = computed<T[]>(() =>
    props.rows.filter((row) => props.selection.selected.value.includes(row.id)),
);
/** For the table's highlighting: `{ "3": true }` for selected row 3. */
const rowSelection = computed<Record<string, boolean>>(() =>
    Object.fromEntries(props.selection.selected.value.map((id) => [String(id), true])),
);
const menu = computed<DropdownMenuItem[][]>(() => props.actions?.(selectedRows.value) ?? []);
const meta = computed(() => ({
    class: { tr: (row: TableRow<T>): string => props.rowClass?.(row.original) ?? "" },
}));
const expanded = ref<Record<string, boolean>>({});

/** The look: a rounded card, a soft header, selected rows tinted with a bar on the left. */
const TABLE_UI = {
    root: "rounded-xl border border-default bg-default",
    thead: "bg-elevated/50",
    th: "py-2.5 text-xs font-medium tracking-wide text-muted uppercase",
    tbody: "select-none",
    tr: "data-[selected=true]:bg-primary/10! data-[selected=true]:shadow-[inset_3px_0_0_var(--ui-primary)]",
    td: "py-3",
} as const;

/** A click, Enter or Space on a row (the table ignores clicks on buttons and links). */
function onSelect(event: Event, row: TableRow<T>): void {
    if (event instanceof KeyboardEvent) {
        if (event.key === "Enter") {
            emit("open", row.original);
        } else {
            props.selection.click(row.original.id, { toggle: true, range: false }); // Space
        }
    } else if (event instanceof MouseEvent && event.detail >= 2) {
        emit("open", row.original); // the second click of a double-click
    } else if (event instanceof MouseEvent) {
        props.selection.click(row.original.id, {
            toggle: event.metaKey || event.ctrlKey,
            range: event.shiftKey,
        });
    }
}

function onKeydown(event: KeyboardEvent): void {
    const withCmd: boolean = event.metaKey || event.ctrlKey;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        const id = props.selection.move(event.key === "ArrowDown" ? 1 : -1, event.shiftKey);
        focusRow(id);
    } else if (event.key === "Escape") {
        props.selection.clear();
    } else if (event.key === "a" && withCmd) {
        props.selection.selectAll();
    } else if ((event.key === "Delete" || event.key === "Backspace") && selectedRows.value.length) {
        emit("delete", selectedRows.value);
    } else {
        return; // not ours: the browser does what it usually does
    }
    event.preventDefault();
}

/** Move the keyboard focus along with the selection, so the page scrolls to it. */
function focusRow(id: number | undefined): void {
    const index: number = props.rows.findIndex((row) => row.id === id);
    // Data rows carry data-selectable; the rows of expanded content don't.
    root.value?.querySelectorAll<HTMLElement>("tbody > tr[data-selectable]")[index]?.focus();
}

/*
 * Dragging rows. SortableJS moves the row in the page itself; it's put back at once, since Vue
 * draws the rows: the page saves the new order, and the table follows the new data.
 */
let sorter: Sortable | undefined;

function onDragEnd(event: SortableEvent): void {
    const { item, from, oldIndex, newIndex, oldDraggableIndex, newDraggableIndex } = event;
    if (
        oldIndex === undefined ||
        newIndex === undefined ||
        oldDraggableIndex === undefined ||
        newDraggableIndex === undefined ||
        oldIndex === newIndex
    ) {
        return;
    }
    from.insertBefore(item, from.children[oldIndex > newIndex ? oldIndex + 1 : oldIndex] ?? null);
    const ids: number[] = props.rows.map((row) => row.id);
    emit("reorder", moved(ids, oldDraggableIndex, newDraggableIndex));
}

watch(
    [() => props.sortable, root],
    ([sortable, element]) => {
        sorter?.destroy();
        sorter = undefined;
        const body: HTMLElement | null | undefined = element?.querySelector("tbody");
        if (sortable && body) {
            sorter = Sortable.create(body, {
                handle: "[data-drag-handle]",
                draggable: "tr[data-selectable]",
                animation: 150,
                onEnd: onDragEnd,
            });
        }
    },
    { flush: "post" },
);

onBeforeUnmount(() => {
    sorter?.destroy();
});

/** Set by a right-click on a row; read (and reset) when the event reaches the wrapper. */
let onRow = false;

function onRowContextmenu(_event: Event, row: TableRow<T>): void {
    onRow = true;
    props.selection.ensure(row.original.id);
}

function onContextmenu(event: MouseEvent): void {
    const inExpanded: boolean =
        event.target instanceof Element && event.target.closest("[data-expanded-content]") !== null;
    if (!onRow && !inExpanded) {
        props.selection.clear(); // empty space: the menu for the list itself
    }
    onRow = false;
    if (inExpanded || menu.value.length === 0) {
        event.stopPropagation(); // nothing of ours to show: the browser's own menu
    }
}
</script>

<template>
    <UContextMenu :items="menu" :disabled="!actions">
        <div>
            <div ref="root" @keydown="onKeydown" @contextmenu="onContextmenu">
                <UTable
                    v-model:expanded="expanded"
                    :data="rows"
                    :columns="allColumns"
                    :get-row-id="(row: T) => String(row.id)"
                    :row-selection="rowSelection"
                    :loading="loading"
                    :empty="empty"
                    :ui="TABLE_UI"
                    :meta="meta"
                    @select="onSelect"
                    @contextmenu="onRowContextmenu"
                >
                    <template #drag-cell>
                        <span
                            data-drag-handle
                            class="flex cursor-grab text-dimmed hover:text-highlighted active:cursor-grabbing"
                            :title="t('common.dragToMove')"
                        >
                            <UIcon name="i-lucide-grip-vertical" class="size-5" />
                        </span>
                    </template>
                    <template #expand-cell="{ row }">
                        <UButton
                            icon="i-lucide-chevron-right"
                            color="neutral"
                            variant="ghost"
                            size="sm"
                            :class="['transition-transform', { 'rotate-90': row.getIsExpanded() }]"
                            :aria-label="t('common.expand')"
                            @click="row.toggleExpanded()"
                        />
                    </template>
                    <template v-if="kind" #kind-cell>
                        <KindIcon :kind="kind" size="sm" />
                    </template>
                    <template v-for="name in cellSlots" :key="name" #[name]="{ row }">
                        <slot :name="name" :row="row" />
                    </template>
                    <template #actions-cell="{ row }">
                        <div class="flex justify-end">
                            <UDropdownMenu
                                :items="menu"
                                @update:open="(open) => open && selection.ensure(row.original.id)"
                            >
                                <UButton
                                    icon="i-lucide-ellipsis-vertical"
                                    color="neutral"
                                    variant="ghost"
                                    :aria-label="t('common.actions')"
                                />
                            </UDropdownMenu>
                        </div>
                    </template>
                    <template #expanded="{ row }">
                        <!-- not "data-expanded": the table puts that on every row -->
                        <div data-expanded-content class="ps-12">
                            <slot name="expanded" :row="row" />
                        </div>
                    </template>
                </UTable>
            </div>
        </div>
    </UContextMenu>
</template>
