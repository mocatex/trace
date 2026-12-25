import UApp from "@nuxt/ui/components/App.vue";
import { useToast } from "@nuxt/ui/composables";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { defineComponent, h, shallowRef, type ShallowRef } from "vue";

import { ApiError } from "@/api/errors";
import {
    saveCopyRegions,
    saveTemplate,
    type Region,
    type RegionInput,
    type Regions,
} from "@/api/regions";
import { i18n } from "@/i18n";
import type { EditRegion } from "@/regions";

import { useRegionEdits, type RegionEdits, type Scope } from "./useRegionEdits";

vi.mock("@/api/regions", () => ({ saveTemplate: vi.fn(), saveCopyRegions: vi.fn() }));
const save = vi.mocked(saveTemplate);
const saveOwn = vi.mocked(saveCopyRegions);

const FORM = 7;
const TEMPLATE: Scope = { kind: "form", id: FORM };

function stored(id: number, y = 0.2): Region {
    return {
        id,
        form_id: FORM,
        submission_id: null,
        replaces_id: null,
        kind: "answer",
        exercise_id: 10,
        page: 1,
        x: 0.1,
        y,
        width: 0.5,
        height: 0.2,
    };
}

/** The backend: stores what it gets, new regions get the next id. */
let nextId = 100;
function answer(regions: RegionInput[]): Regions {
    return {
        margin_pixels: 39,
        regions: regions.map((r) => {
            if (r.id == null) {
                nextId += 1;
            }
            return {
                ...stored(r.id ?? nextId),
                ...r,
                id: r.id ?? nextId,
                form_id: FORM,
                exercise_id: r.exercise_id ?? null,
            };
        }),
    };
}

let cleanUp: (() => void) | undefined;

async function setUp(
    start: Region[],
    reload: () => Promise<void> = () => Promise.resolve(),
): Promise<{ edits: RegionEdits; data: ShallowRef<Regions | undefined> }> {
    const data = shallowRef<Regions | undefined>({ margin_pixels: 39, regions: start });
    let edits: RegionEdits | undefined;
    let toasts: ReturnType<typeof useToast> | undefined;
    const Child = defineComponent(() => {
        edits = useRegionEdits(data, reload);
        toasts = useToast();
        return () => null;
    });
    const wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(Child))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    if (!edits || !toasts) {
        throw new Error("not set up");
    }
    const shared = toasts;
    cleanUp = () => {
        wrapper.unmount();
        shared.clear();
    };
    return { edits, data };
}

afterEach(() => {
    cleanUp?.();
    save.mockReset();
    saveOwn.mockReset();
});

beforeAll(async () => {
    await import("@nuxt/ui/components/Toast.vue");
});

function ys(list: EditRegion[]): (number | null)[] {
    return list.map((r) => r.y);
}

describe("useRegionEdits", () => {
    it("shows a change at once, saves it, and gives the new regions' ids", async () => {
        let finish: (() => void) | undefined;
        save.mockImplementation(
            (_form, regions) =>
                new Promise((resolve) => {
                    finish = () => {
                        resolve(answer(regions));
                    };
                }),
        );
        const { edits, data } = await setUp([stored(1)]);
        const added = edits.change("drawn", TEMPLATE, (list) => [
            ...list,
            { ...list[0], id: null, y: 0.6 } as EditRegion,
        ]);
        expect(ys(edits.shown(TEMPLATE))).toEqual([0.2, 0.6]); // before the backend answers
        expect(data.value?.regions).toHaveLength(1);
        await flushPromises();
        finish?.();
        expect(await added).toEqual([101]);
        expect(data.value?.regions.map((r) => r.id)).toEqual([1, 101]);
        expect(edits.canUndo.value).toBe(true);
    });

    it("shows a short note without Undo for a move; Cmd+Z still undoes it", async () => {
        save.mockImplementation((_form, regions) => Promise.resolve(answer(regions)));
        const { edits } = await setUp([stored(1)]);
        await edits.change(
            "Region changed",
            TEMPLATE,
            (list) => list.map((r) => ({ ...r, y: 0.3 })),
            {
                note: true,
            },
        );
        await flushPromises();
        expect(document.body.textContent).toContain("Region changed");
        const undoButton = [...document.querySelectorAll("button")].find((b) =>
            b.textContent.includes("Undo"),
        );
        expect(undoButton).toBeUndefined();
        expect(edits.canUndo.value).toBe(true);
    });

    it("keeps a copy's own regions apart from the template and saves them by their route", async () => {
        const own: Region = { ...stored(5, 0.25), submission_id: 40, replaces_id: 1 };
        saveOwn.mockImplementation((_copy, regions) =>
            Promise.resolve({
                margin_pixels: 39,
                regions: [
                    stored(1),
                    ...regions.map((r) => ({ ...own, ...r, id: r.id ?? 6, submission_id: 40 })),
                ],
            }),
        );
        const { edits } = await setUp([stored(1), own]);
        const copy: Scope = { kind: "copy", id: 40 };

        expect(edits.shown(TEMPLATE).map((r) => r.id)).toEqual([1]);
        expect(edits.shown(copy).map((r) => [r.id, r.replaces_id])).toEqual([[5, 1]]);
        await edits.change("moved for copy 3", copy, (list) => list.map((r) => ({ ...r, y: 0.3 })));
        expect(saveOwn).toHaveBeenCalledWith(40, [expect.objectContaining({ id: 5, y: 0.3 })]);
        expect(save).not.toHaveBeenCalled();

        edits.undo();
        await flushPromises();
        expect(saveOwn).toHaveBeenLastCalledWith(40, [expect.objectContaining({ id: 5, y: 0.25 })]);
    });

    it("sends nothing for a change that changes nothing", async () => {
        const { edits } = await setUp([stored(1)]);
        expect(await edits.change("nothing", TEMPLATE, (list) => list)).toEqual([]);
        expect(await edits.change("nothing", TEMPLATE, () => null)).toEqual([]);
        expect(save).not.toHaveBeenCalled();
    });

    it("brings a deleted region back as a new one with Undo", async () => {
        save.mockImplementation((_form, regions) => Promise.resolve(answer(regions)));
        const { edits, data } = await setUp([stored(1), stored(2, 0.6)]);
        await edits.change("deleted", TEMPLATE, (list) => list.filter((r) => r.id !== 2));
        edits.undo();
        await flushPromises();
        expect(save.mock.calls[1]?.[1].map((r) => r.id)).toEqual([1, null]);
        expect(data.value?.regions.map((r) => [r.id, r.y])).toEqual([
            [1, 0.2],
            [nextId, 0.6],
        ]);
        expect(edits.canUndo.value).toBe(false);
    });

    it("reloads and forgets the history when the regions were changed meanwhile", async () => {
        save.mockImplementationOnce((_form, regions) => Promise.resolve(answer(regions)));
        save.mockRejectedValueOnce(new ApiError("regions_changed"));
        const reload = vi.fn(() => Promise.resolve());
        const { edits } = await setUp([stored(1)], reload);
        await edits.change("moved", TEMPLATE, (list) => list.map((r) => ({ ...r, y: 0.3 })));
        expect(edits.canUndo.value).toBe(true);
        await edits.change("moved again", TEMPLATE, (list) => list.map((r) => ({ ...r, y: 0.4 })));
        expect(reload).toHaveBeenCalledOnce();
        expect(edits.canUndo.value).toBe(false);
        expect(ys(edits.shown(TEMPLATE))).toEqual([0.3]); // the preview went with the failed change
    });
});
