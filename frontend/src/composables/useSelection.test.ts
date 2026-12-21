import { describe, expect, it } from "vitest";
import { nextTick, ref } from "vue";

import { useSelection } from "./useSelection";

const plain = { toggle: false, range: false };
const cmd = { toggle: true, range: false };
const shift = { toggle: false, range: true };

describe("useSelection", () => {
    it("click selects one row, Cmd-click adds or removes one", () => {
        const s = useSelection(() => [1, 2, 3, 4]);

        s.click(2, plain);
        s.click(4, cmd);
        expect(s.selected.value).toEqual([2, 4]);

        s.click(2, cmd);
        expect(s.selected.value).toEqual([4]);

        s.click(3, plain);
        expect(s.selected.value).toEqual([3]);
    });

    it("Shift-click selects the range from the last plain click, in both directions", () => {
        const s = useSelection(() => [1, 2, 3, 4, 5]);

        s.click(2, plain);
        s.click(4, shift);
        expect(s.selected.value).toEqual([2, 3, 4]);

        s.click(1, shift); // the range starts at 2 again
        expect(s.selected.value).toEqual([1, 2]);

        s.click(5, { toggle: true, range: true }); // Cmd+Shift adds the range
        expect(s.selected.value).toEqual([1, 2, 3, 4, 5]);
    });

    it("arrow keys move the selection; with Shift the range grows", () => {
        const s = useSelection(() => [1, 2, 3]);

        expect(s.move(1, false)).toBe(1); // nothing selected: starts at the top
        expect(s.move(1, false)).toBe(2);
        expect(s.move(1, true)).toBe(3);
        expect(s.selected.value).toEqual([2, 3]);
        expect(s.move(1, false)).toBe(3); // stays at the end
        expect(s.selected.value).toEqual([3]);
    });

    it("right-click keeps a selection that contains the row, otherwise selects only it", () => {
        const s = useSelection(() => [1, 2, 3]);
        s.click(1, plain);
        s.click(2, cmd);

        s.ensure(2);
        expect(s.selected.value).toEqual([1, 2]);

        s.ensure(3);
        expect(s.selected.value).toEqual([3]);
    });

    it("rows that disappear leave the selection", async () => {
        const rows = ref([1, 2, 3]);
        const s = useSelection(() => rows.value);
        s.selectAll();

        rows.value = [1, 3];
        await nextTick();

        expect(s.selected.value).toEqual([1, 3]);
    });
});
