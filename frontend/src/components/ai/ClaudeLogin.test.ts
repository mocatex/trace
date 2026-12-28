import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { cancelLogin, finishLogin, startLogin, type Ai } from "@/api/ai";
import { ApiError } from "@/api/errors";
import { i18n } from "@/i18n";

import ClaudeLogin from "./ClaudeLogin.vue";
import { tokenAi } from "./testing";

vi.mock("@/api/ai");

const LINK = {
    url: "https://claude.ai/oauth/authorize?made-up",
    expires_at: new Date(2026, 11, 27, 15, 10).toISOString(), // 15:10 local time
};
const REFUSED = "Couldn't log in: That code wasn't accepted. Sign in again to get a new code.";

let wrapper: VueWrapper | undefined;

/** Mounted like the section does: every new state comes back in as `ai`. */
function mountLogin(ai: Ai): VueWrapper {
    wrapper = mount(ClaudeLogin, {
        props: {
            ai,
            onChanged: (found: Ai) => wrapper?.setProps({ ai: found }),
        },
        global: { plugins: [i18n, ui] },
    });
    return wrapper;
}

async function paste(login: VueWrapper, code: string): Promise<void> {
    await login.get("input[data-login-code]").setValue(code);
    await login.get("[data-login-panel]").trigger("submit");
    await flushPromises();
}

// The times in these tests are on 27.12.2026, shown without a date only on that day.
beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(2026, 11, 27, 14, 30));
});

afterEach(() => {
    vi.useRealTimers();
    wrapper?.unmount();
    vi.resetAllMocks();
});

describe("ClaudeLogin", () => {
    it("shows the link to open, then takes the code", async () => {
        vi.mocked(startLogin).mockResolvedValue(tokenAi({ login: LINK }));
        const login = mountLogin(tokenAi());
        expect(login.get("[data-log-in]").text()).toBe("Log in with Claude");

        await login.get("[data-log-in]").trigger("click");
        await flushPromises();

        const link = login.get("[data-login-link]");
        expect(link.attributes("href")).toBe(LINK.url);
        expect(link.attributes("target")).toBe("_blank");
        expect(login.text()).toContain("The link works until 15:10.");
        expect(login.get("[data-login-submit]").attributes("disabled")).toBeDefined();

        vi.mocked(finishLogin).mockResolvedValue(tokenAi({ credentials: "login" }));
        await paste(login, "good-code#state");
        expect(finishLogin).toHaveBeenCalledWith("good-code#state");
        expect(login.emitted("loggedIn")).toHaveLength(1);
    });

    it("shows Claude Code's words when it refuses the code, and starts again", async () => {
        vi.mocked(finishLogin).mockRejectedValue(new ApiError("login_failed", [], REFUSED));
        const login = mountLogin(tokenAi({ login: LINK })); // after a reload: still waiting

        await paste(login, "wrong#code");

        const failure: string = login.get("[data-login-failed]").text();
        expect(failure).toContain("Claude Code didn't accept the login");
        expect(failure).toContain(REFUSED);
        expect(login.find("[data-login-panel]").exists()).toBe(false); // the attempt has ended
        expect(login.get("[data-log-in]").text()).toBe("Start again");

        vi.mocked(startLogin).mockResolvedValue(tokenAi({ login: LINK }));
        await login.get("[data-log-in]").trigger("click");
        await flushPromises();
        expect(login.find("[data-login-failed]").exists()).toBe(false);
        expect(login.find("[data-login-panel]").exists()).toBe(true);
    });

    it("cancels", async () => {
        vi.mocked(cancelLogin).mockResolvedValue(tokenAi());
        const login = mountLogin(tokenAi({ login: LINK }));

        await login.get("[data-login-cancel]").trigger("click");
        await flushPromises();

        expect(cancelLogin).toHaveBeenCalledOnce();
        expect(login.find("[data-login-panel]").exists()).toBe(false);
    });

    it("without any login it's the main action", () => {
        const login = mountLogin(tokenAi({ credentials: "none" }));
        expect(login.get("[data-log-in]").classes().join(" ")).toContain("bg-primary");
    });
});
