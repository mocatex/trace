import { ref, watch, type Ref } from "vue";

/** The keys held during a click: Cmd/Ctrl adds or removes one row, Shift selects a range. */
export interface ClickKeys {
    toggle: boolean;
    range: boolean;
}

export interface Selection {
    /** The selected ids, always in list order. */
    selected: Readonly<Ref<number[]>>;
    /** A click on a row (Finder rules, see `ClickKeys`). */
    click: (id: number, keys: ClickKeys) => void;
    /** For right-click and the ⋮ button: a row outside the selection becomes the selection. */
    ensure: (id: number) => void;
    /** Arrow keys: one row down (1) or up (-1); with `extend` (Shift) the range grows.
     * Returns the row moved to, if any. */
    move: (step: 1 | -1, extend: boolean) => number | undefined;
    selectAll: () => void;
    clear: () => void;
}

/**
 * Selecting rows like in Finder or Explorer. `ids` gives the list's ids in display order;
 * rows that disappear from it (deleted, other tab) leave the selection by themselves.
 */
export function useSelection(ids: () => readonly number[]): Selection {
    const selected = ref<number[]>([]);
    /** Where a Shift range starts: the row last clicked without Shift. */
    let anchor: number | undefined;
    /** The row last clicked or moved to; arrow keys move from here. */
    let cursor: number | undefined;

    /** Select exactly `chosen`, stored in list order. */
    function set(chosen: Iterable<number>): void {
        const wanted = new Set(chosen);
        const next: number[] = ids().filter((id) => wanted.has(id));
        if (next.join() !== selected.value.join()) {
            selected.value = next;
        }
    }

    /** All rows from the anchor to `id`, both included. */
    function rangeTo(id: number): number[] {
        const list = ids();
        anchor ??= id;
        const from: number = list.indexOf(anchor);
        const to: number = list.indexOf(id);
        return list.slice(Math.min(from, to), Math.max(from, to) + 1);
    }

    function click(id: number, keys: ClickKeys): void {
        if (keys.range) {
            const range: number[] = rangeTo(id);
            set(keys.toggle ? [...selected.value, ...range] : range);
        } else if (keys.toggle) {
            const has: boolean = selected.value.includes(id);
            set(has ? selected.value.filter((other) => other !== id) : [...selected.value, id]);
            anchor = id;
        } else {
            set([id]);
            anchor = id;
        }
        cursor = id;
    }

    function ensure(id: number): void {
        if (!selected.value.includes(id)) {
            click(id, { toggle: false, range: false });
        }
    }

    function move(step: 1 | -1, extend: boolean): number | undefined {
        const list = ids();
        const at: number = cursor === undefined ? -1 : list.indexOf(cursor);
        // Nothing selected yet: down starts at the top, up at the bottom.
        const index: number = at === -1 ? (step === 1 ? 0 : list.length - 1) : at + step;
        const id: number | undefined = list[Math.min(Math.max(index, 0), list.length - 1)];
        if (id !== undefined) {
            click(id, { toggle: false, range: extend });
        }
        return id;
    }

    function selectAll(): void {
        set(ids());
    }

    function clear(): void {
        selected.value = [];
        anchor = undefined;
        cursor = undefined;
    }

    watch(ids, (now) => {
        set(selected.value);
        if (anchor !== undefined && !now.includes(anchor)) {
            anchor = undefined;
        }
        if (cursor !== undefined && !now.includes(cursor)) {
            cursor = undefined;
        }
    });

    return { selected, click, ensure, move, selectAll, clear };
}
