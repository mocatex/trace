import Sortable, { type SortableEvent } from "sortablejs";
import { onBeforeUnmount, toValue, watch, type MaybeRefOrGetter } from "vue";

export interface SortableOptions {
    /** Off: nothing can be dragged (e.g. a read-only page, or only one item). */
    enabled: MaybeRefOrGetter<boolean>;
    /** CSS selector of the grip, e.g. "[data-drag-handle]"; only it starts a drag. */
    handle: string;
    /** CSS selector of the items that move, e.g. "tr[data-selectable]". */
    draggable: string;
    /** An item was dropped: `from` and `to` count only the draggable items. */
    onMove: (from: number, to: number) => void;
}

/**
 * Drag and drop to reorder the items of a list (SortableJS). SortableJS moves the item in
 * the page itself; it's put back at once, since Vue draws the list: `onMove` changes the
 * data (or saves the new order), and the list follows it.
 */
export function useSortable(
    container: MaybeRefOrGetter<HTMLElement | null | undefined>,
    options: SortableOptions,
): void {
    let sorter: Sortable | undefined;

    function onEnd(event: SortableEvent): void {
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
        from.insertBefore(
            item,
            from.children[oldIndex > newIndex ? oldIndex + 1 : oldIndex] ?? null,
        );
        options.onMove(oldDraggableIndex, newDraggableIndex);
    }

    watch(
        [() => toValue(options.enabled), () => toValue(container)],
        ([enabled, element]) => {
            sorter?.destroy();
            sorter = undefined;
            if (enabled && element) {
                sorter = Sortable.create(element, {
                    handle: options.handle,
                    draggable: options.draggable,
                    animation: 150,
                    onEnd,
                });
            }
        },
        { flush: "post", immediate: true },
    );

    onBeforeUnmount(() => {
        sorter?.destroy();
    });
}
