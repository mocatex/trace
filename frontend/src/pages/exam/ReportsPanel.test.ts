import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchReports, setReportTexts, type ReportCopy } from "@/api/reports";
import { i18n } from "@/i18n";

import ReportsPanel from "./ReportsPanel.vue";

vi.mock("@/api/reports", async (original) => ({
    ...(await original()),
    fetchReports: vi.fn(),
    setReportTexts: vi.fn(),
}));

function copy(id: number, lastName: string, changes: Partial<ReportCopy> = {}): ReportCopy {
    return {
        copy_id: id,
        copy_number: id,
        student: { id, last_name: lastName, first_name: "Kim" },
        variant: null,
        points: 7.5,
        max_points: 10,
        missing: 0,
        mark: 4.75,
        ...changes,
    };
}

let wrapper: VueWrapper;

const DEFAULT = "Upload it in Teams.";

async function show(copies: ReportCopy[], message = ""): Promise<void> {
    vi.mocked(fetchReports).mockResolvedValue({ message, hand_in: DEFAULT, copies });
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/", component: { render: () => null } }],
    });
    const exam = { id: 3 } as unknown as Exam;
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ReportsPanel, { exam }))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

const rows = (): string[] =>
    wrapper.findAll("[data-report]").map((row) =>
        row
            .findAll("th, td")
            .map((cell) => cell.text().replaceAll(/\s+/g, " "))
            .join(" | "),
    );
const frame = (): HTMLIFrameElement | null => document.querySelector("iframe");

beforeEach(() => {
    vi.mocked(setReportTexts).mockImplementation((_, texts) =>
        Promise.resolve({
            message: texts.message,
            hand_in: texts.hand_in || DEFAULT,
            copies: [],
        }),
    );
});

afterEach(() => {
    wrapper.unmount();
    document.body.innerHTML = "";
    vi.clearAllMocks();
});

describe("ReportsPanel", () => {
    it("lists every student by name, with total and mark", async () => {
        await show([copy(1, "Muster"), copy(2, "Ammann", { missing: 1, mark: null })]);
        expect(rows()).toEqual([
            "Ammann Kim | 1 missing7.5 / 10 | – | Preview",
            "Muster Kim | 7.5 / 10 | 4.75 | Preview",
        ]);
    });

    it("names the variants once there are several", async () => {
        await show([copy(1, "Muster", { variant: "A" }), copy(2, "Ammann", { variant: "B" })]);
        expect(rows()[0]).toContain("Ammann Kim | B |");
    });

    it("saves the message before it shows a report with it", async () => {
        await show([copy(1, "Muster")], "Old");
        const field = wrapper.get<HTMLTextAreaElement>("textarea");
        expect(field.element.value).toBe("Old");
        await field.setValue(" Well done! ");
        await wrapper.get("[data-preview='1']").trigger("click");
        await flushPromises();
        expect(setReportTexts).toHaveBeenCalledExactlyOnceWith(3, {
            message: "Well done!",
            hand_in: DEFAULT,
        });
        expect(frame()?.getAttribute("src")).toBe("/api/copies/1/report");
    });

    it("brings the default hand-in text back once the field is left empty", async () => {
        await show([copy(1, "Muster")]);
        const field = wrapper.get<HTMLTextAreaElement>("[data-text='hand_in']");
        expect(field.element.value).toBe(DEFAULT);
        await field.setValue("By mail");
        await field.trigger("blur");
        await flushPromises();
        await field.setValue("");
        await field.trigger("blur");
        await flushPromises();
        expect(setReportTexts).toHaveBeenLastCalledWith(3, { message: "", hand_in: "" });
        expect(field.element.value).toBe(DEFAULT);
    });

    it("goes through the reports, in a frame that can't reach TRACE", async () => {
        await show([copy(1, "Muster"), copy(2, "Ammann")]);
        await wrapper.get("[data-preview='2']").trigger("click");
        await flushPromises();
        expect(frame()?.getAttribute("sandbox")).not.toContain("allow-same-origin");
        document.querySelector<HTMLElement>("[data-next]")?.click();
        await flushPromises();
        expect(frame()?.getAttribute("src")).toBe("/api/copies/1/report");
        expect(document.querySelector("[data-next]")?.hasAttribute("disabled")).toBe(true);
        expect(setReportTexts).not.toHaveBeenCalled();
    });
});
