import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { DOMWrapper, flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { fetchFigureSource, type Figure } from "@/api/figures";
import { i18n } from "@/i18n";

import FigureCutModal from "./FigureCutModal.vue";

vi.mock("@/api/figures", async (original) => ({
    ...(await original<typeof import("@/api/figures")>()),
    fetchFigureSource: vi.fn(),
}));

const FIGURE = { id: 5, name: "flowchart", recuttable: true } as Figure;

let wrapper: VueWrapper | undefined;

async function openDialog(): Promise<VueWrapper> {
    wrapper = mount(
        defineComponent(
            () => () => h(UApp, () => h(FigureCutModal, { figure: FIGURE, open: true })),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    const page = document.querySelector("[data-cut-page]");
    if (page) {
        vi.spyOn(page, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 1000, 1000));
        vi.spyOn(page, "setPointerCapture").mockImplementation(() => undefined);
    }
    return wrapper;
}

function button(label: string): DOMWrapper<HTMLButtonElement> {
    const found = [...document.querySelectorAll("button")].find(
        (b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label,
    );
    if (!found) {
        throw new Error(`no button "${label}"`);
    }
    return new DOMWrapper(found);
}

function pointer(type: string, x: number, y: number): PointerEvent {
    return new PointerEvent(type, { bubbles: true, button: 0, clientX: x, clientY: y });
}

async function drag(target: Element, from: [number, number], to: [number, number]): Promise<void> {
    const page = document.querySelector("[data-cut-page]") ?? target;
    target.dispatchEvent(pointer("pointerdown", ...from));
    page.dispatchEvent(pointer("pointermove", ...to));
    page.dispatchEvent(pointer("pointerup", ...to));
    await flushPromises();
}

function closed(): unknown {
    return wrapper?.findComponent(FigureCutModal).emitted("close");
}

describe("FigureCutModal", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(fetchFigureSource).mockResolvedValue({
            page: 2,
            area: { left: 0.1, top: 0.2, right: 0.5, bottom: 0.4 },
            page_count: 3,
        });
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("shows the figure's page with its area, and cuts only after a change", async () => {
        await openDialog();
        expect(document.querySelector("img")?.getAttribute("src")).toBe(
            "/api/figures/5/source/pages/2",
        );
        expect(document.body.textContent).toContain("Page 2 of 3");
        const area = document.querySelector<HTMLElement>("[data-cut-area]");
        expect(area?.style.left).toBe("10%");
        expect(area?.style.width).toBe("40%");
        expect(button("Cut again from the page").attributes("disabled")).toBeDefined();
    });

    it("cuts a newly drawn area", async () => {
        await openDialog();
        const page = document.querySelector("[data-cut-page]");
        if (!page) {
            throw new Error("no page");
        }
        await drag(page, [600, 500], [900, 800]);
        await button("Cut again from the page").trigger("click");

        const [[cut]] = closed() as [[{ page: number; area: Record<string, number> }]];
        expect(cut.page).toBe(2);
        expect(cut.area.left).toBeCloseTo(0.6);
        expect(cut.area.top).toBeCloseTo(0.5);
        expect(cut.area.right).toBeCloseTo(0.9);
        expect(cut.area.bottom).toBeCloseTo(0.8);
    });

    it("moves the area, and cuts from another page", async () => {
        await openDialog();
        const area = document.querySelector("[data-cut-area]");
        if (!area) {
            throw new Error("no area");
        }
        await drag(area, [200, 300], [300, 400]);
        await button("Next page").trigger("click");
        await button("Cut again from the page").trigger("click");

        const [[cut]] = closed() as [[{ page: number; area: Record<string, number> }]];
        expect(cut.page).toBe(3);
        expect(cut.area.left).toBeCloseTo(0.2);
        expect(cut.area.top).toBeCloseTo(0.3);
        expect(cut.area.right).toBeCloseTo(0.6);
    });
});
