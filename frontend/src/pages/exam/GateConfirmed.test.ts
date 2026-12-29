import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, ref, shallowRef } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import type { Exam } from "@/api/exams";
import { fetchGrading, type Grading } from "@/api/grading";
import type { Job } from "@/api/jobs";
import { backToScans } from "@/api/pseudonymization";
import type { Resource } from "@/composables/useResource";
import { i18n } from "@/i18n";

import { EXAM_KEY } from "./examContext";
import GateConfirmed from "./GateConfirmed.vue";

vi.mock("@/api/grading", () => ({ fetchGrading: vi.fn() }));
vi.mock("@/api/lateExams", () => ({ fetchLateStudents: () => Promise.resolve([]) }));
vi.mock("@/api/pseudonymization", () => ({ backToScans: vi.fn() }));

function exam(status: string): Exam {
    return {
        id: 5,
        status,
        forms: [],
        archived_at: null,
        course: {
            id: 1,
            term: "2026/27",
            school_class: { id: 1, name: "INF23a", archived_at: null },
            module: { id: 1, code: "m319", name: null, archived_at: null },
        },
    } as unknown as Exam;
}

function grading(run: Job["status"] | null): Grading {
    return {
        run: run === null ? null : ({ id: 9, type: "grade", exam_id: 5, status: run } as Job),
    } as Grading;
}

let wrapper: VueWrapper | undefined;
let router: Router;
const reload = vi.fn<() => Promise<void>>();

async function mountLine(of: Exam, run: Job["status"] | null = "done"): Promise<void> {
    i18n.global.locale.value = "en";
    vi.mocked(fetchGrading).mockResolvedValue(grading(run));
    router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    const shared: Resource<Exam> = {
        data: shallowRef(of),
        error: ref(null),
        loading: ref(false),
        reload,
    };
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(GateConfirmed, { exam: of }))),
        {
            global: { plugins: [i18n, ui, router], provide: { [EXAM_KEY as symbol]: shared } },
            attachTo: document.body,
        },
    );
    await flushPromises();
}

function dialog(): HTMLElement | null {
    return document.querySelector<HTMLElement>('[role="dialog"]');
}

function dialogButton(label: string): HTMLButtonElement {
    const found = [...(dialog()?.querySelectorAll("button") ?? [])].find(
        (button) => button.textContent.trim() === label,
    );
    if (!found) {
        throw new Error(`No button "${label}" in the dialog`);
    }
    return found;
}

beforeEach(() => {
    vi.mocked(backToScans).mockResolvedValue(exam("ingest"));
    reload.mockResolvedValue();
});

afterEach(() => {
    wrapper?.unmount();
    wrapper = undefined;
    vi.clearAllMocks();
});

describe("GateConfirmed", () => {
    it("says the pseudonymization is confirmed, in one line", async () => {
        await mountLine(exam("grading"));
        const line = document.querySelector("[data-confirmed]");
        expect(line?.textContent).toContain("Pseudonymization confirmed");
        // What that means is in the (i).
        expect(line?.querySelector("[data-info]")?.getAttribute("aria-label")).toContain(
            "only by their pseudonyms",
        );
    });

    it("asks before going back, and stays when the answer is no", async () => {
        await mountLine(exam("review"));
        document.querySelector<HTMLButtonElement>("[data-back-to-scans]")?.click();
        await flushPromises();
        expect(dialog()?.textContent).toContain("Back to the scans?");
        expect(dialog()?.textContent).toContain("Grades made so far stay.");
        expect(dialog()?.textContent).not.toContain("cancelled");

        dialogButton("Cancel").click();
        await flushPromises();
        expect(backToScans).not.toHaveBeenCalled();
        expect(router.currentRoute.value.path).toBe("/");
    });

    it("says a run on its way is cancelled, and goes back to the scans when asked to", async () => {
        await mountLine(exam("grading"), "running");
        document.querySelector<HTMLButtonElement>("[data-back-to-scans]")?.click();
        await flushPromises();
        expect(dialog()?.textContent).toContain("The grading run on its way is cancelled");

        dialogButton("Back to the scans").click();
        await flushPromises();
        expect(backToScans).toHaveBeenCalledWith(5);
        expect(reload).toHaveBeenCalled();
        expect(router.currentRoute.value.path).toBe("/exams/5/scans");
    });

    it("doesn't offer going back while the class or module is archived", async () => {
        const archived: Exam = exam("grading");
        archived.course.school_class.archived_at = "2026-12-01T00:00:00Z";
        await mountLine(archived);
        expect(document.querySelector("[data-back-to-scans]")).toBeNull();
    });
});
