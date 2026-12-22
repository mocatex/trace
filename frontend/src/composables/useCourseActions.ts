import type { DropdownMenuItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { deleteCourses, type Course } from "@/api/courses";
import CourseModal from "@/components/CourseModal.vue";
import { useUndo } from "@/composables/useUndo";
import { paths } from "@/router/paths";

export interface CourseActions {
    /** The course dialog: a new course (no `course`) or editing one. */
    openCourseModal: (course?: Course) => Promise<void>;
    /** Confirm, hide, then delete after the 10-second Undo. */
    removeCourses: (courses: Course[]) => Promise<void>;
    /** Menu items that open the course, its class and its module, disabled unless `one`
     * course is selected; `without` leaves out the page the menu is on. */
    openItems: (course: Course, one: boolean, without?: "class" | "module") => DropdownMenuItem[];
}

/**
 * What the pages with courses (class page, module page, course overview) do with them.
 * A new course is created for `from` (the class or module of the page); `after` reloads.
 */
export function useCourseActions(
    from: { classId?: number; moduleId?: number },
    after: () => Promise<void>,
): CourseActions {
    const { t } = useI18n();
    const router = useRouter();
    const toast = useToast();
    const overlay = useOverlay();
    const undo = useUndo();

    async function openCourseModal(course?: Course): Promise<void> {
        const modal = overlay.create(CourseModal, { destroyOnClose: true });
        const saved: Course | undefined = await modal.open({ course, ...from }).result;
        if (saved) {
            const key = course ? "courses.saved" : "courses.created";
            toast.add({ title: t(key, { code: saved.module.code }), icon: "i-lucide-check" });
            await after();
        }
    }

    async function removeCourses(courses: Course[]): Promise<void> {
        const ids: number[] = courses.map((c) => c.id);
        await undo.deleteLater({
            kind: "course",
            ids,
            confirm: {
                title: t("courses.confirmTitle", ids.length),
                description: t("courses.confirmText", {
                    names: courses
                        .map((c) => `${c.module.code} · ${c.school_class.name} · ${c.term}`)
                        .join(", "),
                }),
                confirmLabel: t("courses.confirmButton", ids.length),
            },
            done: t("courses.deleted", ids.length),
            run: deleteCourses,
            after,
        });
    }

    function go(path: string): () => void {
        return () => void router.push(path);
    }

    function openItems(
        course: Course,
        one: boolean,
        without?: "class" | "module",
    ): DropdownMenuItem[] {
        const items: Record<"course" | "class" | "module", DropdownMenuItem> = {
            course: {
                label: t("courses.open"),
                icon: "i-lucide-folder-open",
                disabled: !one,
                onSelect: go(paths.course(course.id)),
            },
            class: {
                label: t("classes.open"),
                icon: "i-lucide-users",
                disabled: !one,
                onSelect: go(paths.class(course.school_class.id)),
            },
            module: {
                label: t("modules.open"),
                icon: "i-lucide-book-open",
                disabled: !one,
                onSelect: go(paths.module(course.module.id)),
            },
        };
        return (["course", "class", "module"] as const)
            .filter((target) => target !== without)
            .map((target) => items[target]);
    }

    return { openCourseModal, removeCourses, openItems };
}
