import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref, shallowRef } from "vue";
import { createMemoryHistory, createRouter } from "vue-router";

import type { Exam } from "@/api/exams";
import {
    fetchReports,
    releaseExam,
    setAllReportsSent,
    setDeadline,
    setReportSent,
    setReportTexts,
    type ReportCopy,
    type Reports,
} from "@/api/reports";
import type { Resource } from "@/composables/useResource";
import { i18n } from "@/i18n";

import { EXAM_KEY } from "./examContext";
import ReportsPanel from "./ReportsPanel.vue";

vi.mock("@/api/reports", async (original) => ({
    ...(await original()),
    fetchReports: vi.fn(),
    setReportTexts: vi.fn(),
    releaseExam: vi.fn(),
    setReportSent: vi.fn(),
    setAllReportsSent: vi.fn(),
    setDeadline: vi.fn(),
}));
vi.mock("@/api/lateExams", async (original) => ({
    ...(await original()),
    fetchLateStudents: vi.fn(() => Promise.resolve([])),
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
        report: null,
        ...changes,
    };
}

let wrapper: VueWrapper;

const DEFAULT = "Upload it in Teams.";

function found(copies: ReportCopy[], changes: Partial<Reports> = {}): Reports {
    return { releases: [], message: "", hand_in: DEFAULT, copies, ...changes };
}

const reload = vi.fn(() => Promise.resolve());

async function show(
    copies: ReportCopy[],
    {
        reviewDone = false,
        status,
        ...changes
    }: Partial<Reports> & { reviewDone?: boolean; status?: Exam["status"] } = {},
): Promise<void> {
    vi.mocked(fetchReports).mockResolvedValue(found(copies, changes));
    const router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    const exam = {
        id: 3,
        status: status ?? (changes.releases ? "released" : "review"),
        forms: [],
        review_done: reviewDone,
        archived_at: null,
        course: { school_class: { archived_at: null }, module: { archived_at: null } },
    } as unknown as Exam;
    const resource: Resource<Exam> = {
        data: shallowRef(exam),
        error: ref(null),
        loading: ref(false),
        reload,
    };
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(ReportsPanel, { exam }))),
        {
            global: { plugins: [i18n, ui, router], provide: { [EXAM_KEY as symbol]: resource } },
            attachTo: document.body,
        },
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
        Promise.resolve(found([], { message: texts.message, hand_in: texts.hand_in || DEFAULT })),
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
            "Ammann Kim | 1 missing7.5 / 10 | – | ",
            "Muster Kim | 7.5 / 10 | 4.75 | ",
        ]);
    });

    it("names the variants once there are several", async () => {
        await show([copy(1, "Muster", { variant: "A" }), copy(2, "Ammann", { variant: "B" })]);
        expect(rows()[0]).toContain("Ammann Kim | B |");
    });

    it("saves the message before it shows a report with it", async () => {
        await show([copy(1, "Muster")], { message: "Old" });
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

function sentCopy(id: number, lastName: string, sentAt: string | null): ReportCopy {
    const report = {
        file_name: `${lastName}_Kim.html`,
        file_deadline: null,
        sent_at: sentAt,
        release: 1,
    };
    return copy(id, lastName, { report });
}

const RELEASED = "2026-12-29T10:00:00Z";
const CLASS = { number: 1, released_at: RELEASED, deadline: null };
const has = (selector: string): boolean => wrapper.find(selector).exists();

const typeDate = async (text: string): Promise<void> => {
    const field = document.querySelector<HTMLInputElement>("[role='dialog'] input");
    if (!field) {
        throw new Error("no date field");
    }
    field.value = text;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    await flushPromises();
};

describe("the release", () => {
    it("waits for the review", async () => {
        await show([copy(1, "Muster")]);
        expect(has("[data-release-button]")).toBe(false);
        expect(has("[data-to-review]")).toBe(true);
        expect(has("[data-download], [data-sent]")).toBe(false);
    });

    it("goes ahead without a deadline, and loads the exam again", async () => {
        const after: Reports = found([sentCopy(1, "Muster", null)], { releases: [CLASS] });
        vi.mocked(releaseExam).mockResolvedValue(after);
        await show([copy(1, "Muster")], { reviewDone: true });
        reload.mockClear();
        await wrapper.get("[data-release-button]").trigger("click");
        await flushPromises();
        document.querySelector<HTMLElement>("[data-confirm-deadline]")?.click();
        await vi.waitFor(() => {
            expect(releaseExam).toHaveBeenCalledExactlyOnceWith(3, null);
        });
        await flushPromises();
        expect(reload).toHaveBeenCalledOnce();
        expect(has("[data-text]")).toBe(false);
        expect(wrapper.get("[data-download='1']").attributes("href")).toBe(
            "/api/copies/1/report?download=true",
        );
    });

    it("takes a typed date as the deadline, but nothing that isn't one", async () => {
        const after: Reports = found([sentCopy(1, "Muster", null)], { releases: [CLASS] });
        vi.mocked(releaseExam).mockResolvedValue(after);
        await show([copy(1, "Muster")], { reviewDone: true });
        await wrapper.get("[data-release-button]").trigger("click");
        await flushPromises();
        const confirm = document.querySelector<HTMLButtonElement>("[data-confirm-deadline]");
        for (const wrong of ["soon", "15.01.2020"]) {
            await typeDate(wrong);
            expect(confirm?.disabled).toBe(true);
        }
        await typeDate("15.01.2099");
        expect(confirm?.disabled).toBe(false);
        confirm?.click();
        await vi.waitFor(() => {
            expect(releaseExam).toHaveBeenCalledExactlyOnceWith(3, "2099-01-15");
        });
    });

    it("doesn't go ahead if the teacher's text couldn't be saved", async () => {
        vi.mocked(setReportTexts).mockRejectedValue(new Error("offline"));
        await show([copy(1, "Muster")], { reviewDone: true });
        await wrapper.get("[data-text='message']").setValue("Well done!");
        await wrapper.get("[data-release-button]").trigger("click");
        await flushPromises();
        expect(document.querySelector("[data-confirm-deadline]")).toBeNull();
    });

    it("ticks off what was sent; then it can't be taken back", async () => {
        const other: ReportCopy = sentCopy(2, "Ammann", null);
        await show([sentCopy(1, "Muster", null), other], { releases: [CLASS] });
        expect(has("[data-take-back]")).toBe(true);
        vi.mocked(setReportSent).mockResolvedValue(
            found([sentCopy(1, "Muster", RELEASED), other], { releases: [CLASS] }),
        );
        await wrapper.get("[data-sent='1']").trigger("click");
        await flushPromises();
        expect(setReportSent).toHaveBeenCalledExactlyOnceWith(1, true);
        expect(wrapper.get("[data-sent-progress]").text()).toBe("1 of 2 sent");
        expect(has("[data-take-back]")).toBe(false);
    });

    it("names those whose report doesn't have the deadline", async () => {
        const copies = [sentCopy(1, "Muster", RELEASED), sentCopy(2, "Ammann", null)];
        await show(copies, { releases: [{ ...CLASS, deadline: "2027-01-15" }] });
        expect(wrapper.get("[data-outdated]").text()).toContain("Muster Kim already has");
    });

    it("ticks all off at once in the heading, and takes that back", async () => {
        const some = [sentCopy(1, "Muster", RELEASED), sentCopy(2, "Ammann", null)];
        const all = [sentCopy(1, "Muster", RELEASED), sentCopy(2, "Ammann", RELEASED)];
        await show(some, { releases: [CLASS] });
        const box = (): string | undefined =>
            wrapper.get("[data-sent-all]").attributes("aria-checked");
        const click = async (): Promise<void> => {
            await wrapper.get("[data-sent-all]").trigger("click");
            await flushPromises();
        };
        expect(box()).toBe("mixed");
        vi.mocked(setAllReportsSent).mockResolvedValue(found(all, { releases: [CLASS] }));
        await click();
        expect(setAllReportsSent).toHaveBeenLastCalledWith(3, true);
        expect(box()).toBe("true");
        expect(wrapper.get("[data-sent-progress]").text()).toBe("All reports sent");
        await click();
        expect(setAllReportsSent).toHaveBeenLastCalledWith(3, false);
    });
});

const late = (): ReportCopy => copy(2, "Ammann");
const lateOut = (): ReportCopy => {
    const out: ReportCopy = sentCopy(2, "Ammann", null);
    return { ...out, report: out.report && { ...out.report, release: 2 } };
};

describe("a late exam after the release", () => {
    it("leaves the class's reports to send, and shows no preview before the review", async () => {
        await show([sentCopy(1, "Muster", null), late()], { releases: [CLASS], status: "grading" });
        expect(wrapper.get("[data-sent-progress]").text()).toBe("0 of 1 sent");
        expect(has("[data-sent='1']")).toBe(true);
        expect(has("[data-preview='1']")).toBe(true);
        expect(has("[data-sent='2'], [data-preview='2']")).toBe(false);
        expect(has("[data-release-button], [data-to-review], [data-take-back]")).toBe(false);
        expect(has("[data-text]")).toBe(false); // the texts are the same for everyone
    });

    it("releases only the late report", async () => {
        const after: Reports = found([sentCopy(1, "Muster", RELEASED), lateOut()], {
            releases: [CLASS, { ...CLASS, number: 2 }],
        });
        vi.mocked(releaseExam).mockResolvedValue(after);
        await show([sentCopy(1, "Muster", RELEASED), late()], {
            releases: [CLASS],
            status: "review",
            reviewDone: true,
        });
        await wrapper.get("[data-release-button]").trigger("click");
        await flushPromises();
        expect(document.querySelector("[role='dialog']")?.textContent).toContain(
            "Release 1 report?",
        );
        document.querySelector<HTMLElement>("[data-confirm-deadline]")?.click();
        await vi.waitFor(() => {
            expect(releaseExam).toHaveBeenCalledOnce();
        });
    });

    it("says nothing about deadlines any more once the exam is finished", async () => {
        const releases = [{ ...CLASS, deadline: "2027-01-15" }];
        await show([sentCopy(1, "Muster", RELEASED)], { releases, status: "final" });
        expect(has("[data-sent-progress]")).toBe(true);
        expect(has("[data-download-all]")).toBe(true);
        expect(has("[data-deadline-of]")).toBe(false);
        expect(has("[data-outdated]")).toBe(false);
    });

    it("has a deadline of its own, and can be taken back by itself", async () => {
        const releases = [
            { ...CLASS, deadline: "2027-01-15" },
            { ...CLASS, number: 2 },
        ];
        const copies = [sentCopy(1, "Muster", RELEASED), lateOut()];
        await show(copies, { releases });
        expect(has("[data-take-back]")).toBe(true); // the class's is sent, the late one isn't
        expect(wrapper.get("[data-deadline-of='1']").text()).toContain("Class:");
        const line = wrapper.get("[data-deadline-of='2']");
        expect(line.text()).toContain("Ammann Kim:");
        expect(line.find("[data-outdated]").exists()).toBe(false);
        vi.mocked(setDeadline).mockResolvedValue(found(copies, { releases }));
        await line.get("[data-change-deadline]").trigger("click");
        await flushPromises();
        await typeDate("15.02.2099");
        document.querySelector<HTMLElement>("[data-confirm-deadline]")?.click();
        await vi.waitFor(() => {
            expect(setDeadline).toHaveBeenCalledExactlyOnceWith(3, 2, "2099-02-15");
        });
    });
});
