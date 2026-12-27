import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { defineComponent, h } from "vue";

import type { AssignOption } from "@/components/RegionAssignMenu.vue";
import { i18n } from "@/i18n";
import type { Target } from "@/regions";

import RegionTargetList from "./RegionTargetList.vue";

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
    { target: { kind: "mask" }, label: "Mask", detail: "", color: "#171717", missing: false },
];

/** The list in the app frame (its (i) needs it). */
function list(picked: Target | null, changeable = true): VueWrapper {
    return mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(RegionTargetList, {
                        options: OPTIONS,
                        picked,
                        counts: new Map([[10, 2]]),
                        hidden: { mask: 1, name: 0 },
                        missing: 1,
                        changeable,
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] } },
    ).findComponent(RegionTargetList);
}

describe("RegionTargetList", () => {
    it("shows how many regions each has, which have none, and the picked one", () => {
        const view: VueWrapper = list({ kind: "mask" });
        const rows = view.findAll("ul button");

        expect(view.get("[data-missing]").text()).toBe("1 without a region");
        expect(rows.map((row) => row.text())).toEqual(["1Variablen2", "2Methodenone yet", "Mask1"]);
        expect(rows.map((row) => row.attributes("aria-pressed"))).toEqual([
            "false",
            "false",
            "true",
        ]);
    });

    it("picks with a click, but not while read-only", async () => {
        const view: VueWrapper = list(null);
        await view.findAll("ul button")[1]?.trigger("click");
        expect(view.emitted("pick")).toEqual([[{ kind: "answer", exerciseId: 11 }]]);

        expect(
            list(null, false)
                .findAll("ul button")
                .every((b) => b.attributes("disabled") !== undefined),
        ).toBe(true);
    });
});
