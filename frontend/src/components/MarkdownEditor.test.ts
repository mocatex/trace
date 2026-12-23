import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref, type Ref } from "vue";

import { renderMarkdown } from "@/api/markdown";
import { i18n } from "@/i18n";

import MarkdownEditor from "./MarkdownEditor.vue";

vi.mock("@/api/markdown", () => ({ renderMarkdown: vi.fn() }));

let wrapper: VueWrapper | undefined;

beforeEach(() => {
    vi.mocked(renderMarkdown).mockImplementation((text: string) =>
        Promise.resolve(`<p>${text}</p>`),
    );
});

afterEach(() => {
    wrapper?.unmount();
    vi.clearAllMocks();
});

/** An editor bound to `text`, as the exercise page uses it. */
function mountEditor(start: string): { text: Ref<string>; field: HTMLTextAreaElement } {
    const text = ref<string>(start);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(MarkdownEditor, {
                    html: `<p>${start}</p>`,
                    modelValue: text.value,
                    "onUpdate:modelValue": (v: string) => (text.value = v),
                }),
        ),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    return { text, field: wrapper.get("textarea").element };
}

describe("MarkdownEditor", () => {
    it("shows the preview at once, then follows the typing", async () => {
        const { field } = mountEditor("Alt");
        expect(wrapper?.get(".markdown").html()).toContain("Alt");
        field.value = "Neu";
        field.dispatchEvent(new Event("input"));
        await vi.waitFor(() => {
            expect(wrapper?.get(".markdown").html()).toContain("Neu");
        });
        expect(renderMarkdown).toHaveBeenCalledWith("Neu");
    });

    it("indents by four spaces with Tab", async () => {
        const { text, field } = mountEditor("ab");
        field.setSelectionRange(1, 1);
        field.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true }));
        await vi.waitFor(() => {
            expect(text.value).toBe("a    b");
        });
        expect(field.selectionStart).toBe(5);
    });
});

describe("MarkdownEditor help", () => {
    it("shows the whole help line, | included", () => {
        mountEditor("");
        expect(wrapper?.text()).toContain("- [ ] checkboxes");
        expect(wrapper?.text()).toContain("| tables |, $x^2$");
    });
});
