import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref } from "vue";

import {
    fetchAi,
    fetchSelfTest,
    startSelfTest,
    type Ai,
    type SelfTest,
    type SelfTestCheck,
} from "@/api/ai";
import { ApiError } from "@/api/errors";
import { i18n } from "@/i18n";

import AiSelfTest from "./AiSelfTest.vue";
import { claudeCodeAi } from "./testing";

vi.mock("@/api/ai");

let wrapper: VueWrapper | undefined;

function mountTest(ai: Ai = claudeCodeAi()): VueWrapper {
    const current = ref<Ai>(ai);
    wrapper = mount(
        defineComponent(
            () => () =>
                h(UApp, () =>
                    h(AiSelfTest, {
                        ai: current.value,
                        onChanged: (found: Ai) => (current.value = found),
                    }),
                ),
        ),
        { global: { plugins: [i18n, ui] } },
    );
    return wrapper;
}

function check(id: string, state: SelfTestCheck["state"], changes: Partial<SelfTestCheck> = {}) {
    return { id, state, values: {}, problem: "", remedy: null, resume_at: null, ...changes };
}

function selfTest(checks: SelfTestCheck[], changes: Partial<SelfTest> = {}): SelfTest {
    return {
        with_grading: false,
        started_at: "2026-12-27T13:00:00Z",
        finished_at: null,
        passed: null,
        needs_update: false,
        checks,
        report: null,
        ...changes,
    };
}

const FINISHED: Partial<SelfTest> = { finished_at: "2026-12-27T13:00:09Z" };

describe("AiSelfTest", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout", "Date"] });
        vi.setSystemTime(new Date(2026, 11, 27, 14, 0));
        vi.mocked(fetchSelfTest).mockResolvedValue(null);
    });
    afterEach(() => {
        wrapper?.unmount();
        vi.useRealTimers();
        vi.resetAllMocks();
    });

    it("runs the checks, follows them each second, then folds the passed ones away", async () => {
        vi.mocked(startSelfTest).mockResolvedValue(
            selfTest([check("version", "running"), check("login", "waiting")]),
        );
        vi.mocked(fetchSelfTest)
            .mockResolvedValueOnce(null) // when the page opens
            .mockResolvedValueOnce(
                selfTest([
                    check("version", "passed", { values: { version: "2.1.358" } }),
                    check("login", "running"),
                ]),
            )
            .mockResolvedValue(
                selfTest(
                    [
                        check("version", "passed", { values: { version: "2.1.358" } }),
                        check("login", "passed", { values: { credentials: "login" } }),
                    ],
                    { ...FINISHED, passed: true },
                ),
            );
        const done: Ai = claudeCodeAi({
            last_self_test: {
                at: "2026-12-27T13:00:09Z",
                passed: true,
                with_grading: true,
                version: "2.1.358",
            },
        });
        vi.mocked(fetchAi).mockResolvedValue(done);
        const found = mountTest();
        await flushPromises();

        await found.get("button[data-with-grading]").trigger("click");
        await found.get("[data-run-self-test]").trigger("click");
        await flushPromises();

        expect(startSelfTest).toHaveBeenCalledWith(true);
        expect(found.get('[data-check="version"]').attributes("data-state")).toBe("passed");
        expect(found.get('[data-check="version"] [data-detail]').text()).toBe(
            "2.1.358, as TRACE expects",
        );
        expect(found.get('[data-check="login"]').attributes("data-state")).toBe("running");
        expect(found.get("[data-run-self-test]").attributes("disabled")).toBeDefined();

        await vi.advanceTimersByTimeAsync(1000);
        await flushPromises();

        expect(found.get("[data-summary]").text()).toBe("All 2 checks passed");
        expect(found.find("[data-checks]").exists()).toBe(false); // passed ones fold away
        await found.get("[data-toggle-checks]").trigger("click");
        expect(found.get('[data-check="login"] [data-detail]').text()).toBe(
            "logged in with your Claude account",
        );
        expect(fetchAi).toHaveBeenCalledOnce();
        expect(found.get("[data-last-self-test]").text()).toMatch(/^Last test: .* · passed$/);
        expect(found.find("[data-needs-update]").exists()).toBe(false);

        await vi.advanceTimersByTimeAsync(5000);
        expect(fetchSelfTest).toHaveBeenCalledTimes(3); // no more once it ended
    });

    it("says who can fix a failed check", async () => {
        vi.mocked(fetchSelfTest).mockResolvedValue(
            selfTest(
                [
                    check("login", "failed", {
                        problem: "Claude Code isn't logged in",
                        remedy: "log_in",
                    }),
                    check("grade", "failed", {
                        problem: "The usage window is full",
                        remedy: "wait",
                        resume_at: new Date(2026, 11, 27, 16, 30).toISOString(),
                    }),
                ],
                { ...FINISHED, passed: false },
            ),
        );
        const found = mountTest();
        await flushPromises();

        expect(found.get('[data-check="login"] [data-detail]').text()).toBe(
            "Log in again under Connection.",
        );
        expect(found.get('[data-check="login"] [data-problem]').text()).toBe(
            "Claude Code isn't logged in",
        );
        expect(found.get('[data-check="grade"] [data-detail]').text()).toMatch(
            /^Wait until the usage window resets \(.*16:30\), then test again\.$/,
        );
        expect(found.find("[data-needs-update]").exists()).toBe(false); // the teacher can fix it
        expect(found.get("[data-summary]").text()).toBe("0 of 2 checks passed");
        expect(found.find("[data-toggle-checks]").exists()).toBe(false); // nothing folded
    });

    it("sends what only an update fixes to GitHub, or copies the report", async () => {
        const report = "**Self-test failed**\n\n| version | failed (update): 2.1.999 |\n";
        vi.mocked(fetchSelfTest).mockResolvedValue(
            selfTest(
                [check("version", "failed", { problem: "Claude Code 2.1.999", remedy: "update" })],
                { ...FINISHED, passed: false, needs_update: true, report },
            ),
        );
        const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue();
        vi.stubGlobal("navigator", { clipboard: { writeText } });
        const found = mountTest(claudeCodeAi({ version: "2.1.999" }));
        await flushPromises();

        const link = new URL(found.get("[data-report-issue]").attributes("href") ?? "");
        await found.get("[data-copy-report]").trigger("click");
        await flushPromises();

        expect(found.get('[data-check="version"] [data-detail]').text()).toBe(
            "You can't fix this yourself: TRACE needs an update.",
        );
        expect(`${link.origin}${link.pathname}`).toBe(
            "https://github.com/mocatex/trace/issues/new",
        );
        expect(link.searchParams.get("title")).toBe("Self-test failed: Claude Code 2.1.999");
        expect(link.searchParams.get("body")).toBe(report);
        expect(writeText).toHaveBeenCalledWith(report);
        vi.unstubAllGlobals();
    });

    it("shows a refusal, e.g. one already running", async () => {
        vi.mocked(startSelfTest).mockRejectedValue(
            new ApiError("self_test_running", [], "A self-test is running"),
        );
        const found = mountTest();
        await flushPromises();

        await found.get("[data-run-self-test]").trigger("click");
        await flushPromises();

        expect(document.body.textContent).toContain("A self-test is already running.");
        expect(found.find("[data-checks]").exists()).toBe(false);
    });
});
