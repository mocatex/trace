import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";

import { ApiError } from "@/api/errors";
import { fetchHealth, type Health } from "@/api/health";
import {
    checkForUpdates,
    fetchUpdates,
    requestUpdate,
    saveUpdateCheck,
    type Updates,
} from "@/api/updates";
import { openLink, reloadPage } from "@/browser";
import { i18n } from "@/i18n";

import UpdateNotice from "./UpdateNotice.vue";
import VersionSection from "./VersionSection.vue";

vi.mock("@/api/health");
vi.mock("@/api/updates");
vi.mock("@/browser");

const NEWER: Updates["newer"] = [
    { version: "0.3.0", html: "<p>Three</p>" },
    { version: "0.2.0", html: "<p>Two</p>" },
];

function updates(changes: Partial<Updates> = {}): Updates {
    return {
        version: "0.1.0",
        can_check: true,
        enabled: true,
        checked_at: "2026-12-30T08:00:00Z",
        check_failed: false,
        newer: NEWER,
        news: [
            { version: "0.1.0", html: "<p>One</p>" },
            { version: "0.0.9", html: "<p>Before</p>" },
        ],
        can_update: true,
        ...changes,
    };
}

function healthOf(version: string): Health {
    const folder = { system: "mac", path: "/x", key: "42", can_update: true } as const;
    return { version, data_folder: folder } as Health;
}

let wrapper: VueWrapper | undefined;

async function show(found: Updates, component: object = UpdateNotice): Promise<void> {
    vi.mocked(fetchUpdates).mockResolvedValue(found);
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(component))),
        { global: { plugins: [i18n, ui] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

async function click(selector: string): Promise<void> {
    find(selector)?.click();
    await vi.advanceTimersByTimeAsync(0);
    await flushPromises();
}

beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    localStorage.clear();
});
afterEach(() => {
    wrapper?.unmount();
    document.body.innerHTML = "";
    vi.useRealTimers();
});

it("offers the newest version with what's new since this one", async () => {
    await show(updates());
    expect(find("[data-update]")?.textContent.trim()).toBe("Update to 0.3.0");
    await click("[data-update]");
    const notes = find("[data-update-notes]")?.textContent;
    expect(notes).toContain("Three");
    expect(notes).toContain("Two");
});

it("shows nothing while this is the newest version", async () => {
    await show(updates({ newer: [] }));
    expect(find("[data-update]")).toBeNull();
});

it("asks for the update, opens the link and reloads once the new version answers", async () => {
    vi.mocked(fetchHealth).mockResolvedValue(healthOf("0.1.0"));
    vi.mocked(requestUpdate).mockResolvedValue();
    await show(updates());
    await click("[data-update]");
    await click("[data-update-now]");
    expect(openLink).toHaveBeenCalledExactlyOnceWith("trace://update/42");
    expect(find("[data-updating]")).not.toBeNull();

    vi.mocked(fetchHealth).mockResolvedValue(null); // restarting
    await vi.advanceTimersByTimeAsync(4000);
    expect(reloadPage).not.toHaveBeenCalled();
    vi.mocked(fetchHealth).mockResolvedValue(healthOf("0.3.0"));
    await vi.advanceTimersByTimeAsync(6000);
    expect(reloadPage).toHaveBeenCalledOnce();
});

it("says so when TRACE is working, and doesn't open the link", async () => {
    vi.mocked(fetchHealth).mockResolvedValue(healthOf("0.1.0"));
    vi.mocked(requestUpdate).mockRejectedValue(new ApiError("trace_busy"));
    await show(updates());
    await click("[data-update]");
    await click("[data-update-now]");
    expect(find("[data-update-problem]")?.textContent).toContain("TRACE is working on an exam");
    expect(openLink).not.toHaveBeenCalled();
    expect(find("[data-update-now]")).not.toBeNull(); // can be tried again
});

it("explains what to do where the link isn't set up", async () => {
    await show(updates({ can_update: false }));
    await click("[data-update]");
    expect(find("[data-update-now]")).toBeNull();
    expect(find("[data-update-by-hand]")).not.toBeNull();
});

it("says once that an update worked, but not on the first visit", async () => {
    await show(updates({ newer: [] }));
    expect(document.body.textContent).not.toContain("was updated");
    wrapper?.unmount();

    await show(updates({ version: "0.2.0", newer: [] }));
    expect(document.body.textContent).toContain("TRACE was updated to version 0.2.0");
    wrapper?.unmount();
    expect(localStorage.getItem("trace-version")).toBe("0.2.0");
});

it("lets the teacher check now and switch the daily check off", async () => {
    await show(updates({ newer: [], checked_at: null }), VersionSection);
    vi.mocked(checkForUpdates).mockResolvedValue(updates());
    await click("[data-check-updates]");
    expect(find("[data-checked]")?.textContent).toContain("TRACE 0.3.0 is available");

    vi.mocked(saveUpdateCheck).mockResolvedValue(updates({ enabled: false }));
    await click("[data-daily] button, button[data-daily]");
    expect(saveUpdateCheck).toHaveBeenCalledExactlyOnceWith(false);

    await click("[data-show-news]");
    expect(find("[data-news]")?.textContent).toContain("Before");
});

it("doesn't offer to look for versions when built from the code", async () => {
    await show(updates({ can_check: false, newer: [] }), VersionSection);
    expect(find("[data-check-updates]")).toBeNull();
    expect(find("[data-from-code]")).not.toBeNull();
});
