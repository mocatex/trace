import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ScanPage } from "@/api/scans";
import { i18n } from "@/i18n";

import RegionCanvas, { type CanvasRegion } from "./RegionCanvas.vue";

const PAGE: ScanPage = {
    id: 1,
    upload_id: 1,
    copy_id: 1,
    source_index: 0,
    rotation: 0,
    rendered: true,
    width: 1000,
    height: 1000,
    empty: false,
    set_aside: false,
    auto_rotated: false,
    image_url: "/api/pages/1/image",
    thumbnail_url: "/api/pages/1/thumbnail",
};

const REGION: CanvasRegion = {
    key: "r5",
    saved: true,
    rect: { x: 0.2, y: 0.2, width: 0.4, height: 0.4 },
    color: "#0284c7",
    label: "1",
    description: "Exercise 1",
    kind: "answer",
};

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
});

/** The canvas on a page drawn 1000 × 1000 px at the top left, so pixels / 1000 = fractions. */
function mountCanvas(props: Partial<InstanceType<typeof RegionCanvas>["$props"]> = {}): VueWrapper {
    wrapper = mount(RegionCanvas, {
        props: {
            page: PAGE,
            regions: [REGION],
            selected: null,
            margin: { x: 0.02, y: 0.02 },
            editable: true,
            draft: null,
            alt: "Copy 1, page 1",
            height: "40rem",
            ...props,
        },
        global: { plugins: [i18n, ui] },
        attachTo: document.body,
    });
    const box: Element = wrapper.get("[data-region-canvas]").element;
    vi.spyOn(box, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 1000, 1000));
    vi.spyOn(box, "setPointerCapture").mockImplementation(() => undefined);
    return wrapper;
}

function pointer(type: string, x: number, y: number): PointerEvent {
    return new PointerEvent(type, {
        bubbles: true,
        button: 0,
        clientX: x,
        clientY: y,
        pointerId: 1,
    });
}

/** Press on `target`, move to (x2, y2), let go there: one drag. */
function dragFrom(target: Element, from: [number, number], to: [number, number]): void {
    const box: Element = wrapper?.get("[data-region-canvas]").element ?? target;
    target.dispatchEvent(pointer("pointerdown", ...from));
    box.dispatchEvent(pointer("pointermove", ...to));
    box.dispatchEvent(pointer("pointerup", ...to));
}

describe("RegionCanvas", () => {
    it("draws a new region by dragging on the page", () => {
        const canvas = mountCanvas();
        const box = canvas.get("[data-region-canvas]").element;
        dragFrom(box, [700, 800], [100, 650]);
        expect(canvas.emitted("draw")).toEqual([[{ x: 0.1, y: 0.65, width: 0.6, height: 0.15 }]]);
    });

    it("takes a tiny drag on the page as a click: nothing selected", () => {
        const canvas = mountCanvas({ selected: "r5" });
        const box = canvas.get("[data-region-canvas]").element;
        dragFrom(box, [700, 800], [702, 801]);
        expect(canvas.emitted("draw")).toBeUndefined();
        expect(canvas.emitted("select")).toEqual([[null]]);
    });

    it("selects a region and moves it", () => {
        const canvas = mountCanvas();
        dragFrom(canvas.get("[data-region='r5']").element, [300, 300], [350, 400]);
        expect(canvas.emitted("select")?.[0]).toEqual(["r5"]);
        const [key, rect] = canvas.emitted("change")?.[0] ?? [];
        expect(key).toBe("r5");
        expect(rect).toMatchObject({ x: 0.25, y: 0.3, width: 0.4, height: 0.4 });
    });

    it("leaves a region alone when it's clicked without moving", () => {
        const canvas = mountCanvas();
        dragFrom(canvas.get("[data-region='r5']").element, [300, 300], [300, 300]);
        expect(canvas.emitted("change")).toBeUndefined();
    });

    it("draws over a region while something is picked, and still selects it on a click", () => {
        const canvas = mountCanvas({ drawOver: true });
        const region = canvas.get("[data-region='r5']").element;
        dragFrom(region, [300, 300], [500, 350]); // e.g. a mask over a whole-page answer
        expect(canvas.emitted("draw")).toEqual([[{ x: 0.3, y: 0.3, width: 0.2, height: 0.05 }]]);
        expect(canvas.emitted("change")).toBeUndefined();
        dragFrom(region, [300, 300], [301, 300]); // a click
        expect(canvas.emitted("select")).toEqual([["r5"]]);
    });

    it("moves the selected region even while something is picked", () => {
        const canvas = mountCanvas({ drawOver: true, selected: "r5" });
        dragFrom(canvas.get("[data-region='r5']").element, [300, 300], [350, 400]);
        expect(canvas.emitted("draw")).toBeUndefined();
        expect(canvas.emitted("change")?.[0]?.[0]).toBe("r5");
    });

    it("shows the handles of the selected region only, and resizes by them", async () => {
        const canvas = mountCanvas();
        expect(canvas.findAll("[data-handle]")).toHaveLength(0);
        await canvas.setProps({ selected: "r5" });
        expect(canvas.findAll("[data-handle]")).toHaveLength(8);
        dragFrom(canvas.get("[data-handle='se']").element, [600, 600], [700, 900]);
        const [, rect] = canvas.emitted("change")?.[0] ?? [];
        expect(rect).toMatchObject({ x: 0.2, y: 0.2, width: 0.5, height: 0.7 });
    });

    it("can't change anything when not editable, and can't drag a region not saved yet", async () => {
        const canvas = mountCanvas({ editable: false, selected: "r5" });
        expect(canvas.findAll("[data-handle]")).toHaveLength(0);
        dragFrom(canvas.get("[data-region-canvas]").element, [700, 800], [100, 500]);
        expect(canvas.emitted("draw")).toBeUndefined();

        await canvas.setProps({ editable: true, regions: [{ ...REGION, saved: false }] });
        dragFrom(canvas.get("[data-region='r5']").element, [300, 300], [350, 400]);
        expect(canvas.emitted("change")).toBeUndefined();
    });

    it("shows the margin around every region, cut to the page", () => {
        const canvas = mountCanvas({
            regions: [
                REGION,
                {
                    ...REGION,
                    key: "r6",
                    kind: "mask",
                    rect: { x: 0, y: 0, width: 0.3, height: 0.1 },
                },
            ],
        });
        const margins = canvas.findAll(".border-dashed").map((m) => m.attributes("style"));
        expect(margins[0]).toContain("left: 18%");
        expect(margins[1]).toContain("left: 0%");
        expect(margins[1]).toContain("top: 0%");
    });
});
