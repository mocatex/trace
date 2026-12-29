import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, watch, type ComputedRef } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import type { Exam, ExamForm } from "@/api/exams";
import { addLateVariant, fetchLateStudents, planLateExam, type LateStudent } from "@/api/lateExams";
import LateExamModal from "@/components/LateExamModal.vue";
import { useBackToScans } from "@/composables/useBackToScans";
import { useResource } from "@/composables/useResource";
import { lateExamPossible } from "@/examState";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

/** What the dialog closes with: who writes later, and which version. */
export type LatePlan = { studentIds: number[] } & (
    | { version: "new"; copyFrom: number }
    /** `upload`: their scan is there, go on to it. */
    | { version: number; upload: boolean }
);

/** The students who write one version later. */
export interface LateGroup {
    form: ExamForm;
    students: LateStudent[];
}

export interface LateExams {
    /** Someone has no copy and can still write the exam later: the button shows. */
    possible: ComputedRef<boolean>;
    /** Who writes later, by version. */
    groups: ComputedRef<LateGroup[]>;
    /** Asks who writes which version, and goes on from there. */
    open: () => Promise<void>;
    /** On to the upload of a scan of this version (back to the scans first, if needed). */
    upload: (form: ExamForm) => Promise<void>;
    /** They don't write it later any more: just absent. */
    cancel: (group: LateGroup) => Promise<void>;
    /** The students again, e.g. after someone was marked absent. */
    reloadStudents: () => Promise<void>;
}

/** Late exams on the Students, Grading, Review and Reports steps. `changed` loads the exam again. */
export function useLateExams(exam: () => Exam, changed: () => Promise<void>): LateExams {
    const { t } = useI18n();
    const toast = useToast();
    const router = useRouter();
    const overlay = useOverlay();
    const { goBack } = useBackToScans(changed);
    const students = useResource<LateStudent[]>(() =>
        lateExamPossible(exam()) && !exam().is_evaluation
            ? fetchLateStudents(exam().id)
            : Promise.resolve([]),
    );
    watch(
        () => exam().status,
        () => void students.reload(),
    );

    function fail(error: unknown): void {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    }

    async function reload(): Promise<void> {
        await Promise.all([students.reload(), changed()]);
    }

    const possible = computed<boolean>(() => (students.data.value ?? []).length > 0);
    const groups = computed<LateGroup[]>(() =>
        exam().forms.flatMap((form) => {
            const late: LateStudent[] = (students.data.value ?? []).filter(
                (student) => student.late_form_id === form.id,
            );
            return late.length > 0 ? [{ form, students: late }] : [];
        }),
    );

    async function open(): Promise<void> {
        const dialog = overlay.create(LateExamModal, { destroyOnClose: true });
        const plan: LatePlan | undefined = await dialog.open({
            forms: exam().forms,
            students: students.data.value ?? [],
        }).result;
        if (plan === undefined) {
            return;
        }
        try {
            if (plan.version === "new") {
                const updated: Exam = await addLateVariant(
                    exam().id,
                    plan.studentIds,
                    plan.copyFrom,
                );
                const added: ExamForm | undefined = updated.forms.at(-1);
                await reload();
                toast.add({
                    title: t("lateExams.variantAdded", { label: added?.label ?? "" }),
                    icon: "i-lucide-check",
                });
                if (added) {
                    await router.push(paths.variant(exam().id, added.id));
                }
                return;
            }
            await planLateExam(exam().id, plan.studentIds, plan.version);
            await reload();
        } catch (error: unknown) {
            fail(error);
            await reload();
            return;
        }
        const form: ExamForm | undefined = exam().forms.find((f) => f.id === plan.version);
        if (plan.upload && form) {
            await upload(form);
        } else {
            toast.add({ title: t("lateExams.noted"), icon: "i-lucide-check" });
        }
    }

    async function upload(form: ExamForm): Promise<void> {
        const to: string = paths.lateScan(exam().id, form.id);
        await (exam().status === "ingest" ? router.push(to) : goBack(exam(), to));
    }

    async function cancel(group: LateGroup): Promise<void> {
        try {
            await planLateExam(
                exam().id,
                group.students.map((s) => s.id),
                null,
            );
        } catch (error: unknown) {
            fail(error);
        }
        await reload();
    }

    return { possible, groups, open, upload, cancel, reloadStudents: students.reload };
}
