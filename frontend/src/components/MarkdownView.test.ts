import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";

import MarkdownView from "./MarkdownView.vue";

let wrapper: VueWrapper | undefined;

afterEach(() => {
    wrapper?.unmount();
});

/** Waits until KaTeX (loaded on first use) has drawn the formulas. */
async function formulasDrawn(): Promise<void> {
    await vi.waitFor(() => {
        expect(wrapper?.find(".katex").exists()).toBe(true);
    });
}

describe("MarkdownView", () => {
    it("shows the renderer's HTML", () => {
        wrapper = mount(MarkdownView, { props: { html: "<p><strong>fett</strong></p>" } });
        expect(wrapper.get(".markdown strong").text()).toBe("fett");
    });

    it("draws formulas with KaTeX, within the text and on their own line", async () => {
        wrapper = mount(MarkdownView, {
            props: {
                html: '<p><span class="math inline">x^2</span></p><div class="math block">\\frac{a}{b}</div>',
            },
        });
        await formulasDrawn();
        expect(wrapper.find(".math.inline .katex").exists()).toBe(true);
        expect(wrapper.find(".math.inline .katex-display").exists()).toBe(false);
        expect(wrapper.find(".math.block .katex-display").exists()).toBe(true);
    });

    it("draws the formulas again when the text changes", async () => {
        wrapper = mount(MarkdownView, { props: { html: "<p>none</p>" } });
        await flushPromises();
        await wrapper.setProps({ html: '<p><span class="math inline">y</span></p>' });
        await formulasDrawn();
    });

    it("opens links in a new tab", async () => {
        wrapper = mount(MarkdownView, {
            props: { html: '<p><a href="https://example.org">x</a></p>' },
        });
        await flushPromises();
        const link: HTMLAnchorElement = wrapper.get("a").element;
        expect([link.target, link.rel]).toEqual(["_blank", "noopener noreferrer"]);
    });

    it("says so when there's nothing to show", () => {
        wrapper = mount(MarkdownView, { props: { html: "", empty: "No task yet" } });
        expect(wrapper.text()).toBe("No task yet");
    });
});
