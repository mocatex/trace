import UApp from "@nuxt/ui/components/App.vue";
import { useToast } from "@nuxt/ui/composables";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { i18n } from "@/i18n";

import { UNDO_MS, useUndo, type Undo } from "./useUndo";

vi.mock("@/composables/useConfirm", () => ({
    useConfirm: () => () => Promise.resolve(true), // every confirm dialog answers yes
}));

/** Undoes what `setUp` did; called after each test. */
let cleanUp: (() => void) | undefined;

/** useUndo inside UApp, as in the app, so its toasts really show (and close). */
async function setUp(): Promise<Undo> {
    let undo: Undo | undefined;
    let toasts: ReturnType<typeof useToast> | undefined;
    const Child = defineComponent(() => {
        undo = useUndo();
        toasts = useToast();
        return () => null;
    });
    const wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(Child))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
    if (!undo || !toasts) {
        throw new Error("not set up");
    }
    const shared = toasts; // Nuxt UI's toast list is shared: empty it for the next test
    cleanUp = () => {
        wrapper.unmount();
        shared.clear();
    };
    return undo;
}

/** Click the Undo button of the toast on screen. */
function clickUndo(): void {
    const button = [...document.querySelectorAll("button")].find((b) =>
        b.textContent.includes("Undo"),
    );
    if (!button) {
        throw new Error("no Undo button");
    }
    button.click();
}

const confirm = { title: "", description: "", confirmLabel: "" };

describe("useUndo", () => {
    beforeAll(async () => {
        // The toaster loads the toast component on first use; load it now, while time is real.
        await import("@nuxt/ui/components/Toast.vue");
    });
    beforeEach(() => {
        vi.useFakeTimers(); // 10 seconds pass in an instant
    });
    afterEach(() => {
        cleanUp?.();
        vi.useRealTimers();
        document.body.innerHTML = "";
    });

    it("deletes only when the toast's time is up, hiding the rows meanwhile", async () => {
        const undo = await setUp();
        const run = vi.fn(() => Promise.resolve());
        const after = vi.fn(() => Promise.resolve());

        await undo.deleteLater({ kind: "module", ids: [3], confirm, done: "Gone", run, after });
        await vi.advanceTimersByTimeAsync(UNDO_MS - 1000);
        expect(undo.isPending("module", 3)).toBe(true);
        expect(undo.withoutPending("module", [{ id: 2 }, { id: 3 }])).toEqual([{ id: 2 }]);
        expect(run).not.toHaveBeenCalled();

        await vi.advanceTimersByTimeAsync(2000);
        await flushPromises();
        expect(run).toHaveBeenCalledWith([3]);
        expect(after).toHaveBeenCalled();
        expect(undo.isPending("module", 3)).toBe(false);
    });

    it("waits while the mouse is on the toast", async () => {
        const undo = await setUp();
        const run = vi.fn(() => Promise.resolve());
        await undo.deleteLater({
            kind: "module",
            ids: [5],
            confirm,
            done: "Gone",
            run,
            after: vi.fn(),
        });
        const toasts = document.querySelector("[data-slot='viewport']");

        await vi.advanceTimersByTimeAsync(5000);
        toasts?.dispatchEvent(new Event("pointermove")); // the mouse moves onto the toast
        await vi.advanceTimersByTimeAsync(UNDO_MS * 2);
        expect(run).not.toHaveBeenCalled();

        toasts?.dispatchEvent(new Event("pointerleave")); // and leaves it: 5 s are left
        await vi.advanceTimersByTimeAsync(6000);
        await flushPromises();
        expect(run).toHaveBeenCalled();
    });

    it("shows the rows again even when the reload after the deletion fails", async () => {
        const undo = await setUp();
        const after = vi.fn(() => Promise.reject(new Error("offline")));

        await undo.deleteLater({
            kind: "module",
            ids: [6],
            confirm,
            done: "Gone",
            run: vi.fn(() => Promise.resolve()),
            after,
        });
        await vi.advanceTimersByTimeAsync(UNDO_MS + 1000);
        await flushPromises();

        expect(after).toHaveBeenCalled();
        expect(undo.isPending("module", 6)).toBe(false);
    });

    it("deletes nothing when Undo is clicked", async () => {
        const undo = await setUp();
        const run = vi.fn(() => Promise.resolve());

        await undo.deleteLater({
            kind: "module",
            ids: [4],
            confirm,
            done: "Gone",
            run,
            after: vi.fn(),
        });
        await vi.advanceTimersByTimeAsync(1000);
        clickUndo();
        await vi.advanceTimersByTimeAsync(UNDO_MS * 2);

        expect(run).not.toHaveBeenCalled();
        expect(undo.isPending("module", 4)).toBe(false);
    });

    it("changes right away and reverses the change on Undo", async () => {
        const undo = await setUp();
        const run = vi.fn(() => Promise.resolve());
        const reverse = vi.fn(() => Promise.resolve());

        await undo.changeNow({
            done: "Archived",
            run,
            undo: reverse,
            after: () => Promise.resolve(),
        });
        expect(run).toHaveBeenCalled();
        await vi.advanceTimersByTimeAsync(100);
        clickUndo();
        await vi.advanceTimersByTimeAsync(100);
        await flushPromises();

        expect(reverse).toHaveBeenCalled();
    });
});
