import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it } from "vitest";
import { defineComponent, h } from "vue";

import { i18n } from "@/i18n";

import InfoLabel from "./InfoLabel.vue";
import InfoTip from "./InfoTip.vue";
import SettingsSection from "./SettingsSection.vue";

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
});

function inApp(render: () => ReturnType<typeof h>): VueWrapper {
    wrapper = mount(
        defineComponent(() => () => h(UApp, render)),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return wrapper;
}

describe("InfoTip", () => {
    it("is a small button named by its text, which isn't on the page itself", () => {
        const view: VueWrapper = inApp(() => h(InfoTip, { text: "Grades without an AI." }));
        const button = view.get("button[data-info]");
        expect(button.attributes("type")).toBe("button");
        expect(button.attributes("aria-label")).toBe("Grades without an AI.");
        expect(view.text()).toBe("");
    });

    it("sits beside a field's label, which keeps its text", () => {
        const view: VueWrapper = inApp(() =>
            h(InfoLabel, { label: "Exam code", info: "Names the exam." }),
        );
        expect(view.text()).toBe("Exam code");
        expect(view.get("[data-info]").attributes("aria-label")).toBe("Names the exam.");
    });

    it("shows in a setting's title only when the setting has an explanation", () => {
        const plain: VueWrapper = inApp(() => h(SettingsSection, { title: "Appearance" }));
        expect(plain.find("[data-info]").exists()).toBe(false);
        plain.unmount();

        const explained: VueWrapper = inApp(() =>
            h(SettingsSection, { title: "Language", info: "Of TRACE itself." }),
        );
        expect(explained.get("h2").text()).toBe("Language");
        expect(explained.get("h2 [data-info]").attributes("aria-label")).toBe("Of TRACE itself.");
    });
});
