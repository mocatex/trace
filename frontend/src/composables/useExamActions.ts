import type { DropdownMenuItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { deleteExams, examFileUrl, type Exam, type ExamSummary } from "@/api/exams";
import ExamFileModal from "@/components/ExamFileModal.vue";
import ExamModal from "@/components/ExamModal.vue";
import { useArchiving } from "@/composables/useArchiving";
import { useUndo } from "@/composables/useUndo";
import { courseArchived } from "@/examState";
import { paths } from "@/router/paths";

export interface ExamActions {
    /** The "New exam" dialog, for `courseId` or with a course to choose; opens the new exam. */
    openExamModal: (courseId?: number) => Promise<void>;
    /** Copy `source` into a course chosen in the dialog; opens the copy. */
    openCopyModal: (source: ExamSummary) => Promise<void>;
    /** Import a TRACE exam file into `courseId`, or a course chosen in the dialog; opens it. */
    openExamFileModal: (courseId?: number) => Promise<void>;
    /** Confirm, hide, then move to the trash after the 10-second Undo. Exams of an archived class
     * or module are read-only: say so, without asking first. */
    removeExams: (exams: ExamSummary[]) => Promise<void>;
    /** The menu for the selected exams: open it (and its course, unless the menu is on the
     * course page) or what students contest, copy it (also from archived classes: that's how old exams are reused),
     * then archive, unarchive and delete (not for exams of an archived class or module: they're
     * read-only with it). */
    menu: (selected: ExamSummary[], where: MenuPlace) => DropdownMenuItem[][];
}

export interface MenuPlace {
    onCoursePage: boolean;
    readOnly: boolean;
}

const ids = (exams: ExamSummary[]): number[] => exams.map((e) => e.id);

/** The browser downloads the exam's TRACE exam file (named `<exam code>.trace.zip`). */
function download(exam: ExamSummary): void {
    const link: HTMLAnchorElement = document.createElement("a");
    link.href = examFileUrl(exam.id);
    link.download = "";
    link.click();
}

/** What the pages with exams (course page, Exams page) do with them; `after` reloads. */
export function useExamActions(after: () => Promise<void>): ExamActions {
    const { t } = useI18n();
    const router = useRouter();
    const toast = useToast();
    const overlay = useOverlay();
    const undo = useUndo();
    const setArchived = useArchiving("exams", after);

    async function openExamModal(courseId?: number): Promise<void> {
        const modal = overlay.create(ExamModal, { destroyOnClose: true });
        const saved: Exam | undefined = await modal.open({ courseId }).result;
        if (saved) {
            toast.add({
                title: t("exams.created", { title: saved.title }),
                icon: "i-lucide-check",
            });
            await router.push(paths.exam(saved.id));
        }
    }

    async function openCopyModal(source: ExamSummary): Promise<void> {
        const modal = overlay.create(ExamModal, { destroyOnClose: true });
        const saved: Exam | undefined = await modal.open({ source }).result;
        if (saved) {
            toast.add({
                title: t("exams.copied", { title: saved.title }),
                description: t("exams.copiedHint"),
                icon: "i-lucide-check",
            });
            await router.push(paths.exam(saved.id));
        }
    }

    async function openExamFileModal(courseId?: number): Promise<void> {
        const modal = overlay.create(ExamFileModal, { destroyOnClose: true });
        const saved: Exam | undefined = await modal.open({ courseId }).result;
        if (saved) {
            toast.add({
                title: t("examFile.imported", { title: saved.title }),
                description: t("exams.copiedHint"),
                icon: "i-lucide-check",
            });
            await router.push(paths.exam(saved.id));
        }
    }

    async function removeExams(exams: ExamSummary[]): Promise<void> {
        if (exams.some((e) => courseArchived(e.course))) {
            toast.add({
                title: t("exams.courseArchived"),
                color: "error",
                icon: "i-lucide-ban",
            });
            return;
        }
        const chosen: number[] = ids(exams);
        await undo.deleteLater({
            kind: "exam",
            ids: chosen,
            confirm: {
                title: t("exams.confirmTitle", chosen.length),
                description: t(
                    "exams.confirmText",
                    { names: exams.map((e) => `${e.title} (${e.exam_code})`).join(", ") },
                    chosen.length,
                ),
                confirmLabel: t("exams.confirmButton", chosen.length),
            },
            done: t("exams.deleted", chosen.length),
            run: deleteExams,
            after,
        });
    }

    function menu(selected: ExamSummary[], where: MenuPlace): DropdownMenuItem[][] {
        const [first] = selected;
        if (!first) {
            return [];
        }
        const one: boolean = selected.length === 1;
        const open: DropdownMenuItem[] = [
            {
                label: t("exams.open"),
                icon: "i-lucide-folder-open",
                disabled: !one,
                onSelect: () => void router.push(paths.exam(first.id)),
            },
        ];
        if (!where.onCoursePage) {
            open.push({
                label: t("courses.open"),
                icon: "i-lucide-library",
                disabled: !one,
                onSelect: () => void router.push(paths.course(first.course.id)),
            });
        }
        if (!first.is_evaluation) {
            open.push({
                label: t("contested.open"),
                icon: "i-lucide-message-square-warning",
                disabled: !one || !first.released,
                onSelect: () => void router.push(paths.exam(first.id, "contested")),
            });
        }
        const copy: DropdownMenuItem[] = [
            {
                label: t("exams.copy"),
                icon: "i-lucide-copy",
                disabled: !one,
                onSelect: () => void openCopyModal(first),
            },
            {
                label: t("examFile.download"),
                icon: "i-lucide-file-down",
                disabled: !one,
                onSelect: () => {
                    download(first);
                },
            },
        ];
        if (where.readOnly) {
            return [open, copy];
        }
        const n: number = selected.length;
        const archived: boolean = selected.every((e) => e.archived_at !== null);
        const unchangeable: boolean = selected.some((e) => courseArchived(e.course));
        return [
            open,
            copy,
            [
                archived
                    ? {
                          label: one ? t("common.unarchive") : t("common.unarchiveN", { n }),
                          icon: "i-lucide-archive-restore",
                          onSelect: () => void setArchived(ids(selected), false),
                      }
                    : {
                          label: one ? t("common.archive") : t("common.archiveN", { n }),
                          icon: "i-lucide-archive",
                          disabled: unchangeable,
                          onSelect: () => void setArchived(ids(selected), true),
                      },
            ],
            [
                {
                    label: one ? t("common.delete") : t("common.deleteN", { n }),
                    icon: "i-lucide-trash-2",
                    color: "error",
                    disabled: unchangeable,
                    onSelect: () => void removeExams(selected),
                },
            ],
        ];
    }

    return { openExamModal, openCopyModal, openExamFileModal, removeExams, menu };
}
