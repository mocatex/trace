import { readFileSync } from "node:fs";
import { runInThisContext } from "node:vm";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/**
 * The form in the student reports (backend/src/trace_app/reports/templates/report.js), run as a
 * browser would on the page a report has. The page and the file it has to make are shared with
 * the backend's tests: test_report.py checks that the template still makes this page and that
 * TRACE can read this file.
 */
const BACKEND = "../backend";
const SCRIPT = readFileSync(`${BACKEND}/src/trace_app/reports/templates/report.js`, "utf-8");
const PAGE = readFileSync(`${BACKEND}/tests/fixtures/reports/form.html`, "utf-8");
const FILE: unknown = JSON.parse(
    readFileSync(`${BACKEND}/tests/fixtures/reports/veto.json`, "utf-8"),
);

const REASONS = ["My loop starts at 0, see line 2.", "Die Klasse «Übung» ist richtig."];
const BEFORE = "2026-11-02T18:22:00+01:00";

const files: { name: string; content: Blob }[] = [];
let leaving: AbortController;

function open(now: string): void {
    vi.setSystemTime(new Date(now));
    document.body.innerHTML = PAGE;
    runInThisContext(SCRIPT);
}

function get(selector: string, among = document.body): HTMLElement {
    const found = among.querySelector<HTMLElement>(selector);
    if (!found) {
        throw new Error(`Nothing matches ${selector}`);
    }
    return found;
}

const dialog = (): HTMLElement => get("#contest-dialog");
const valueOf = (selector: string, among?: HTMLElement): string =>
    (get(selector, among) as HTMLTextAreaElement).value;
/** Closes the page; false if it asks first. */
const leave = (): boolean => window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
const seen = (selector: string): boolean => !get(selector).closest("[hidden]");
const boxes = (id: string): boolean[] =>
    [...document.querySelectorAll<HTMLInputElement>(`[data-contest="${id}"]`)].map(
        (box) => box.checked,
    );

function tick(id: string, among?: HTMLElement): void {
    get(`[data-contest="${id}"]`, among).click();
}

function write(id: string, reason: string, among?: HTMLElement): void {
    const field = get(`[data-reason="${id}"]`, among) as HTMLTextAreaElement;
    field.value = reason;
    field.dispatchEvent(new Event("input", { bubbles: true }));
}

async function created(): Promise<unknown> {
    get("#contest-create").click();
    return JSON.parse((await files.at(-1)?.content.text()) ?? "null") as unknown;
}

beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    leaving = new AbortController();
    const listen = window.addEventListener.bind(window);
    vi.spyOn(window, "addEventListener").mockImplementation(
        (type: string, listener: EventListenerOrEventListenerObject) => {
            listen(type, listener, { signal: leaving.signal }); // gone after each test
        },
    );
    let content: Blob | undefined;
    URL.createObjectURL = (blob) => {
        content = blob as Blob;
        return "blob:veto";
    };
    URL.revokeObjectURL = () => undefined;
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
        this: HTMLAnchorElement,
    ) {
        files.push({ name: this.download, content: content ?? new Blob() });
    });
    // jsdom has no modal dialogs
    HTMLDialogElement.prototype.showModal = function () {
        this.open = true;
    };
    HTMLDialogElement.prototype.close = function () {
        this.open = false;
    };
});

afterEach(() => {
    leaving.abort();
    files.length = 0;
    document.body.innerHTML = "";
    vi.restoreAllMocks();
    vi.useRealTimers();
});

describe("the form in a report", () => {
    it("makes the file TRACE reads", async () => {
        open(BEFORE);
        tick("14");
        tick("15");
        write("14", ` ${REASONS[0] ?? ""}\n`);
        write("15", REASONS[1] ?? "");
        get("#contest-check").click();
        expect(dialog().hasAttribute("open")).toBe(true);
        const file = (await created()) as { created_at: string };
        expect(file).toEqual({ ...(FILE as object), created_at: file.created_at });
        expect(file.created_at).toMatch(/^2026-11-02T\d\d:22:00[+-]\d\d:\d\d$/);
        expect(Date.parse(file.created_at)).toBe(Date.parse(BEFORE));
        expect(files.at(-1)?.name).toBe("veto_M319-INF23A-01_kT3vX9aQ.json");
        expect(get("#contest-done").textContent).toContain("isn't handed in yet");
    });

    it("shows one choice everywhere: overview, exercise and panel", () => {
        open(BEFORE);
        expect(seen("#contest-bar")).toBe(false);
        tick("15", get("table"));
        expect(boxes("15")).toEqual([true, true, true]);
        expect(boxes("14")).toEqual([false, false, false]);
        expect(get("#contest-count").textContent).toBe("1 exercise chosen");
        write("15", "One text", get("article:nth-of-type(2)"));
        expect(valueOf('[data-reason="15"]', dialog())).toBe("One text");
        tick("14", dialog());
        expect(get("#contest-count").textContent).toBe("2 exercises chosen");
        tick("14", dialog());
        tick("15", dialog());
        expect(boxes("15")).toEqual([false, false, false]);
        expect(seen("#contest-bar")).toBe(false);
    });

    it("asks for a real reason before it makes a file", async () => {
        open(BEFORE);
        tick("14");
        write("14", "- ... -");
        get("#contest-check").click();
        expect(await created()).toBeNull();
        expect(seen('dialog [data-error="14"]')).toBe(true);
        expect(document.activeElement).toBe(get('dialog [data-reason="14"]'));
        write("14", REASONS[0] ?? "");
        expect(seen('dialog [data-error="14"]')).toBe(false);
        expect(await created()).not.toBeNull();
    });

    it("needs at least one exercise", async () => {
        open(BEFORE);
        expect(await created()).toBeNull();
        expect(seen("#contest-none")).toBe(true);
    });

    it("offers the same as text, to copy by hand where the browser can't", async () => {
        open(BEFORE);
        tick("14");
        write("14", REASONS[0] ?? "");
        get("#contest-copy").click();
        await vi.waitFor(() => {
            expect(seen("#contest-done")).toBe(true);
        });
        expect(get("#contest-done").textContent).toContain("Select the whole text");
        const text = valueOf("#contest-text");
        expect(JSON.parse(text)).toMatchObject({ report_token: "kT3vX9aQ2m" });
        write("14", "Another reason, longer"); // the text no longer fits
        expect(seen("#contest-text")).toBe(false);
    });

    it("warns before a choice is lost, until the file is made", async () => {
        open(BEFORE);
        expect(leave()).toBe(true);
        tick("14");
        write("14", REASONS[0] ?? "");
        expect(leave()).toBe(false);
        await created();
        expect(leave()).toBe(true);
    });

    it("still works after the deadline, but says so", async () => {
        open("2026-11-10T12:00:00");
        expect([seen("[data-in-time]"), seen("[data-late]")]).toEqual([true, false]);
        open("2026-11-11T00:00:00");
        expect([seen("[data-in-time]"), seen("[data-late]")]).toEqual([false, true]);
        tick("14");
        write("14", REASONS[0] ?? "");
        expect(await created()).not.toBeNull();
    });

    it("says what to do where scripts don't run", () => {
        document.body.innerHTML = PAGE;
        expect(seen("[data-no-form]")).toBe(true);
        expect(seen("table [data-contest]")).toBe(false);
        open(BEFORE);
        expect(seen("[data-no-form]")).toBe(false);
        expect(seen("table [data-contest]")).toBe(true);
    });
});
