import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import { defineComponent, h } from "vue";

import { useFileDropGuard } from "@/composables/useFileDropGuard";

function dragEvent(type: string, types: string[]): Event {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { types, files: [] } });
    return event;
}

describe("useFileDropGuard", () => {
    const App = defineComponent({
        setup() {
            useFileDropGuard();
        },
        render: () => h("div"),
    });

    it("keeps the browser from opening a file dropped anywhere", () => {
        const app = mount(App);
        for (const type of ["dragover", "drop"]) {
            const event: Event = dragEvent(type, ["Files"]);
            window.dispatchEvent(event);
            expect(event.defaultPrevented).toBe(true);
        }
        app.unmount();
    });

    it("leaves other drags alone, e.g. a row dragged to reorder", () => {
        const app = mount(App);
        const event: Event = dragEvent("drop", ["text/plain"]);
        window.dispatchEvent(event);
        expect(event.defaultPrevented).toBe(false);
        app.unmount();
    });
});
