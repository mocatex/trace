import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref, type Ref } from "vue";

import type { Figure } from "@/api/figures";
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

/** Figure "erd" with its picture at `url` (a replaced picture gets a new address). */
function figure(url: string): Figure {
    return {
        id: 1,
        name: "erd",
        file_name: "erd.png",
        media_type: "image/png",
        width: 400,
        height: 300,
        pixel_ratio: 1,
        origin: "upload",
        placed: true,
        recuttable: false,
        updated_at: "2026-12-23T10:00:00Z",
        url,
    };
}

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
                h(UApp, () =>
                    h(MarkdownEditor, {
                        html: `<p>${start}</p>`,
                        modelValue: text.value,
                        "onUpdate:modelValue": (v: string) => (text.value = v),
                        exerciseId: 7,
                        addPicture,
                    }),
                ),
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

    it("draws the preview again when a figure changes while the text stays", async () => {
        const figures = ref<Figure[]>([figure("/api/figure-files/old.png")]);
        wrapper = mount(
            defineComponent(
                () => () =>
                    h(UApp, () =>
                        h(MarkdownEditor, {
                            html: "<p>Alt</p>",
                            modelValue: "![](figure:erd)",
                            exerciseId: 7,
                            figures: figures.value,
                        }),
                    ),
            ),
            { global: { plugins: [i18n, ui] } },
        );
        await new Promise((resolve) => setTimeout(resolve, 200)); // past the 150 ms wait
        expect(renderMarkdown).not.toHaveBeenCalled();

        figures.value = [figure("/api/figure-files/new.png")]; // picture replaced
        await vi.waitFor(() => {
            expect(renderMarkdown).toHaveBeenCalledWith("![](figure:erd)", 7);
        });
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
    it("puts the whole formatting help, | included, into the (i) beside Source", () => {
        mountEditor("");
        const help: string = wrapper?.get("[data-info]").attributes("aria-label") ?? "";
        expect(help).toContain("- [ ] checkboxes");
        expect(help).toContain("| tables |, $x^2$");
        expect(wrapper?.text()).not.toContain("checkboxes"); // not on the page itself
    });
});
