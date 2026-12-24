import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import { i18n } from "@/i18n";
import type { Target } from "@/regions";

import RegionAssignMenu, { type AssignOption } from "./RegionAssignMenu.vue";

const OPTIONS: AssignOption[] = [
    {
        target: { kind: "answer", exerciseId: 10 },
        label: "1",
        detail: "Variablen",
        color: "#0284c7",
        missing: false,
    },
    {
        target: { kind: "answer", exerciseId: 11 },
        label: "2",
        detail: "Methode",
        color: "#7c3aed",
        missing: true,
    },
    {
        target: { kind: "mask" },
        label: "Mask",
        detail: "the name",
        color: "#171717",
        missing: false,
    },
];

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
});

function mountMenu(suggested: Target): VueWrapper {
    wrapper = mount(RegionAssignMenu, {
        props: { options: OPTIONS, suggested, existing: false },
        global: { plugins: [i18n, ui] },
        attachTo: document.body,
    });
    return wrapper;
}

async function press(menu: VueWrapper, key: string): Promise<void> {
    await menu.get("[role='listbox']").trigger("keydown", { key });
}

function highlighted(menu: VueWrapper): string {
    return menu.get("[aria-selected='true']").text();
}

describe("RegionAssignMenu", () => {
    it("opens with the suggestion highlighted and the focus on the list", () => {
        const menu = mountMenu({ kind: "answer", exerciseId: 11 });
        expect(highlighted(menu)).toContain("Methode");
        expect(document.activeElement).toBe(menu.get("[role='listbox']").element);
    });

    it("takes the suggestion with Enter", async () => {
        const menu = mountMenu({ kind: "answer", exerciseId: 11 });
        await press(menu, "Enter");
        expect(menu.emitted("choose")).toEqual([[{ kind: "answer", exerciseId: 11 }]]);
    });

    it("moves with the arrow keys, round and round", async () => {
        const menu = mountMenu({ kind: "answer", exerciseId: 10 });
        await press(menu, "ArrowUp");
        expect(highlighted(menu)).toContain("Mask");
        await press(menu, "ArrowDown");
        await press(menu, "ArrowDown");
        await press(menu, "Enter");
        expect(menu.emitted("choose")).toEqual([[{ kind: "answer", exerciseId: 11 }]]);
    });

    it("chooses by a click, and the button takes the highlighted one", async () => {
        const menu = mountMenu({ kind: "mask" });
        await menu.findAll("[role='option']")[0]?.trigger("click");
        const use = menu.findAll("button").find((b) => b.text().startsWith("Use"));
        await use?.trigger("click");
        expect(menu.emitted("choose")).toEqual([
            [{ kind: "answer", exerciseId: 10 }],
            [{ kind: "mask" }],
        ]);
    });

    it("cancels with Escape and the Cancel button", async () => {
        const menu = mountMenu({ kind: "mask" });
        await press(menu, "Escape");
        await menu
            .findAll("button")
            .find((b) => b.text() === "Cancel")
            ?.trigger("click");
        expect(menu.emitted("cancel")).toHaveLength(2);
        expect(menu.emitted("choose")).toBeUndefined();
    });

    it("marks the exercises that have no region yet", () => {
        const menu = mountMenu({ kind: "mask" });
        const marked = menu.findAll("[role='option']").map((o) => o.find("[aria-label]").exists());
        expect(marked).toEqual([false, true, false]);
    });
});
