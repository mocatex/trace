import UApp from "@nuxt/ui/components/App.vue";
import ui from "@nuxt/ui/vue-plugin";
import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { defineComponent, h, shallowRef } from "vue";
import { createMemoryHistory, createRouter, type Router } from "vue-router";

import type { Exam, ExamForm, ExamStatus } from "@/api/exams";
import { fetchGrading, type Grading } from "@/api/grading";
import { addLateVariant, fetchLateStudents, planLateExam, type LateStudent } from "@/api/lateExams";
import { backToScans } from "@/api/pseudonymization";
import LateExamButton from "@/components/LateExamButton.vue";
import LatePlans from "@/components/LatePlans.vue";
import { useConfirm } from "@/composables/useConfirm";
import { i18n } from "@/i18n";

import { useLateExams } from "./useLateExams";

vi.mock("@/api/lateExams");
vi.mock("@/api/pseudonymization");
vi.mock("@/api/grading", () => ({ fetchGrading: vi.fn() }));
vi.mock("@/composables/useConfirm", () => ({ useConfirm: vi.fn() }));
const confirm = vi.fn<() => Promise<boolean>>();
vi.mocked(useConfirm).mockReturnValue(confirm);

const CLASS = {
    id: 1,
    kind: "class",
    label: null,
    total: 10,
    in_preparation: false,
    released: false,
    exercises: [],
} as unknown as ExamForm;
const A = { ...CLASS, kind: "variant", label: "A" } as ExamForm;
const B = {
    ...A,
    id: 2,
    label: "B",
    in_preparation: true,
    exercises: [{ rubric_ready: false }],
} as unknown as ExamForm;

function exam(status: ExamStatus, forms: ExamForm[]): Exam {
    return {
        id: 5,
        status,
        is_evaluation: false,
        archived_at: null,
        course: { school_class: { archived_at: null }, module: { archived_at: null } },
        forms,
    } as unknown as Exam;
}

function student(id: number, last: string, form: number | null = null): LateStudent {
    return { id, last_name: last, first_name: "Kim", absent: form !== null, late_form_id: form };
}

let wrapper: VueWrapper | undefined;
let router: Router;

/** A step with the button and the plans; reloading the exam gives `after`. */
async function open(
    students: LateStudent[],
    status: ExamStatus = "review",
    forms: ExamForm[] = [CLASS],
    after: ExamForm[] = forms,
): Promise<void> {
    vi.mocked(fetchLateStudents).mockResolvedValue(students);
    router = createRouter({
        history: createMemoryHistory(),
        routes: [{ path: "/:any(.*)*", component: { render: () => null } }],
    });
    const shown = shallowRef<Exam>(exam(status, forms));
    const Step = defineComponent(() => {
        const late = useLateExams(
            () => shown.value,
            () => {
                shown.value = exam(status, after);
                return Promise.resolve();
            },
        );
        return () => [
            h(LateExamButton, { late, variant: "ghost" }),
            h(LatePlans, { exam: shown.value, late }),
        ];
    });
    wrapper = mount(
        defineComponent(() => () => h(UApp, () => h(Step))),
        { global: { plugins: [i18n, ui, router] }, attachTo: document.body },
    );
    await flushPromises();
}

function find(selector: string): HTMLElement | null {
    return document.querySelector<HTMLElement>(selector);
}

async function click(selector: string): Promise<void> {
    const found = find(selector);
    if (!found) {
        throw new Error(`no ${selector}`);
    }
    found.click();
    await flushPromises();
}

const version = (value: string): string => `[data-late-version] [role="radio"][value="${value}"]`;

describe("useLateExams", () => {
    beforeEach(() => {
        i18n.global.locale.value = "en";
        vi.mocked(fetchGrading).mockResolvedValue({ run: null } as Grading);
        vi.mocked(planLateExam).mockResolvedValue();
        vi.mocked(backToScans).mockResolvedValue(exam("ingest", [CLASS]));
    });
    afterEach(() => {
        wrapper?.unmount();
        document.body.innerHTML = "";
        vi.clearAllMocks();
    });

    it("isn't offered when everyone has a copy, or once the exam is final", async () => {
        await open([]);
        expect(find("[data-late-exam]")).toBeNull();
        wrapper?.unmount();
        vi.clearAllMocks();
        await open([student(7, "Huber")], "final");
        expect(find("[data-late-exam]")).toBeNull();
        expect(fetchLateStudents).not.toHaveBeenCalled();
    });

    it("makes a new variant for the chosen students, and goes to its exercises", async () => {
        vi.mocked(addLateVariant).mockResolvedValue(exam("review", [A, B]));
        await open([student(7, "Huber"), student(8, "Meier")]);
        await click("[data-late-exam]");
        await click(version("new"));
        expect(find("[data-late-create]")?.hasAttribute("disabled")).toBe(true); // who?

        document
            .querySelectorAll<HTMLElement>('[data-late-students] [role="checkbox"]')[1]
            ?.click();
        await flushPromises();
        await click("[data-late-create]");
        expect(addLateVariant).toHaveBeenCalledWith(5, [8], 1);
        expect(router.currentRoute.value.fullPath).toBe("/exams/5/exercises?variant=2");
        expect(backToScans).not.toHaveBeenCalled(); // the exam stays where it is
    });

    it("goes back to the scans for a scan that is there, after asking", async () => {
        confirm.mockResolvedValueOnce(true);
        await open([student(7, "Huber")]);
        await click("[data-late-exam]");
        await click(version("1")); // the only student is chosen already
        await click("[data-late-upload]");
        expect(planLateExam).toHaveBeenCalledWith(5, [7], 1);
        expect(backToScans).toHaveBeenCalledWith(5);
        expect(router.currentRoute.value.fullPath).toBe("/exams/5/scans?late=1");
    });

    it("stays when the answer to going back is no; the plan is kept", async () => {
        confirm.mockResolvedValueOnce(false);
        await open([student(7, "Huber")]);
        await click("[data-late-exam]");
        await click(version("1"));
        await click("[data-late-upload]");
        expect(planLateExam).toHaveBeenCalledWith(5, [7], 1);
        expect(backToScans).not.toHaveBeenCalled();
        expect(router.currentRoute.value.path).toBe("/");
    });

    it("lists who writes later, with what the variant needs, and takes it back", async () => {
        await open([student(7, "Huber", 2), student(8, "Meier")], "grading", [A, B]);
        const plan = find('[data-late-form="2"]');
        expect(plan?.textContent).toContain("Later: Huber Kim");
        expect(plan?.textContent).toContain("Variant B");
        expect(plan?.textContent).toContain("1 rubric");
        expect(plan?.querySelector("a")?.getAttribute("href")).toBe("/exams/5/exercises?variant=2");
        await click("[data-late-cancel]");
        expect(planLateExam).toHaveBeenCalledWith(5, [7], null);
    });

    it("needs no way back while the scans are open", async () => {
        await open([student(7, "Huber", 1)], "ingest");
        await click("[data-late-scan]");
        expect(backToScans).not.toHaveBeenCalled();
        expect(router.currentRoute.value.fullPath).toBe("/exams/5/scans?late=1");
    });
});
