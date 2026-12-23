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

type AddPicture = (file: File, origin: "upload" | "pasted") => Promise<string | undefined>;

/** An editor bound to `text`, as the exercise page uses it. */
function mountEditor(
    start: string,
    addPicture?: AddPicture,
): { text: Ref<string>; field: HTMLTextAreaElement } {
    const text = ref<string>(start);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(MarkdownEditor, {
                    html: `<p>${start}</p>`,
                    modelValue: text.value,
                    "onUpdate:modelValue": (v: string) => (text.value = v),
                    exerciseId: 7,
                    addPicture,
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
        expect(renderMarkdown).toHaveBeenCalledWith("Neu", 7); // with the exercise's figures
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

/** A paste event with a file, as a browser sends it for a screenshot (jsdom has none). */
function pasteFile(field: HTMLTextAreaElement, file: File): Event {
    const event = new Event("paste", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "clipboardData", { value: { files: [file] } });
    field.dispatchEvent(event);
    return event;
}

describe("MarkdownEditor pictures", () => {
    it("adds a pasted picture as a figure and places it at the cursor", async () => {
        const addPicture = vi.fn<AddPicture>().mockResolvedValue("fig-1");
        const { text, field } = mountEditor("Oben\nUnten", addPicture);
        field.setSelectionRange(5, 5);
        const screenshot = new File(["png"], "image.png", { type: "image/png" });
        expect(pasteFile(field, screenshot).defaultPrevented).toBe(true);
        await vi.waitFor(() => {
            expect(text.value).toBe("Oben\n\n![](figure:fig-1)\n\nUnten");
        });
        expect(addPicture).toHaveBeenCalledWith(screenshot, "pasted");
    });

    it("leaves the text alone when the picture couldn't be added", async () => {
        const addPicture = vi.fn<AddPicture>().mockResolvedValue(undefined);
        const { text, field } = mountEditor("Text", addPicture);
        pasteFile(field, new File(["gif"], "a.gif", { type: "image/gif" }));
        await vi.waitFor(() => {
            expect(addPicture).toHaveBeenCalled();
        });
        expect(text.value).toBe("Text");
    });

    it("pastes text as usual", () => {
        const addPicture = vi.fn<AddPicture>();
        const { field } = mountEditor("Text", addPicture);
        const event = pasteFile(field, new File(["x"], "notes.txt", { type: "text/plain" }));
        expect(event.defaultPrevented).toBe(false);
        expect(addPicture).not.toHaveBeenCalled();
    });
});

describe("MarkdownEditor help", () => {
    it("shows the whole help line, | included", () => {
        mountEditor("");
        expect(wrapper?.text()).toContain("- [ ] checkboxes");
        expect(wrapper?.text()).toContain("| tables |, $x^2$");
    });
});
