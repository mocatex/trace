<script setup lang="ts">
import type { DropdownMenuItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { archiveClasses, fetchClass, unarchiveClasses, type SchoolClass } from "@/api/classes";
import { deleteCourses, fetchCoursesOfClass, type Course } from "@/api/courses";
import AppPage from "@/components/AppPage.vue";
import ClassNameModal from "@/components/ClassNameModal.vue";
import CourseCard from "@/components/CourseCard.vue";
import CourseModal from "@/components/CourseModal.vue";
import EmptyState from "@/components/EmptyState.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useResource } from "@/composables/useResource";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";

/** One class: its courses as cards, then its students (M1.8b). */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const router = useRouter();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

const schoolClass = useResource(() => fetchClass(props.id));
const courses = useResource(() => fetchCoursesOfClass(props.id));

/** Archived classes are read-only: no changes until unarchived. */
const archived = computed<boolean>(() => Boolean(schoolClass.data.value?.archived_at));
/** Courses waiting to be deleted (Undo still possible) are hidden. */
const shownCourses = computed<Course[]>(() =>
    (courses.data.value ?? []).filter((c) => !undo.isPending("course", c.id)),
);

async function rename(current: SchoolClass): Promise<void> {
    const modal = overlay.create(ClassNameModal, { destroyOnClose: true });
    const saved: SchoolClass | undefined = await modal.open({ schoolClass: current }).result;
    if (saved) {
        toast.add({ title: t("classes.renamed", { name: saved.name }), icon: "i-lucide-check" });
        await schoolClass.reload();
    }
}

/** Archive or unarchive; reversible, so no confirm dialog, but an Undo button. */
async function setArchived(value: boolean): Promise<void> {
    const ids: number[] = [props.id];
    const [run, reverse] = value
        ? [archiveClasses, unarchiveClasses]
        : [unarchiveClasses, archiveClasses];
    await undo.changeNow({
        done: t(value ? "classes.archived" : "classes.unarchived", 1),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: schoolClass.reload,
    });
}

/** New course for this class (no `course`), or edit one. */
async function openCourseModal(course?: Course): Promise<void> {
    const modal = overlay.create(CourseModal, { destroyOnClose: true });
    const saved: Course | undefined = await modal.open({ course, classId: props.id }).result;
    if (saved) {
        const key = course ? "courses.saved" : "courses.created";
        toast.add({ title: t(key, { code: saved.module.code }), icon: "i-lucide-check" });
        await courses.reload();
    }
}

async function removeCourse(course: Course): Promise<void> {
    await undo.deleteLater({
        kind: "course",
        ids: [course.id],
        confirm: {
            title: t("courses.confirmTitle", 1),
            description: t("courses.confirmText", {
                names: `${course.module.code} · ${course.term}`,
            }),
            confirmLabel: t("courses.confirmButton", 1),
        },
        done: t("courses.deleted", 1),
        run: deleteCourses,
        after: courses.reload,
    });
}

/** The ⋮ and right-click menu of a course card; only Open while the class is archived. */
function courseActions(course: Course): DropdownMenuItem[][] {
    const openItem: DropdownMenuItem = {
        label: t("courses.open"),
        icon: "i-lucide-folder-open",
        onSelect: () => void router.push(`/courses/${String(course.id)}`),
    };
    if (archived.value) {
        return [[openItem]];
    }
    return [
        [
            openItem,
            {
                label: t("common.edit"),
                icon: "i-lucide-pencil",
                onSelect: () => void openCourseModal(course),
            },
        ],
        [
            {
                label: t("common.delete"),
                icon: "i-lucide-trash-2",
                color: "error",
                onSelect: () => void removeCourse(course),
            },
        ],
    ];
}
</script>

<template>
    <AppPage>
        <UAlert
            v-if="schoolClass.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(schoolClass.error.value)"
        />
        <template v-else-if="schoolClass.data.value">
            <PageHeader
                kind="class"
                :title="schoolClass.data.value.name"
                :trail="[
                    { label: t('nav.classes'), to: '/classes', icon: KINDS.class.icon },
                    { label: schoolClass.data.value.name },
                ]"
            >
                <template #badges>
                    <UBadge
                        v-if="archived"
                        :label="t('common.archivedBadge')"
                        color="neutral"
                        variant="subtle"
                    />
                </template>
                <template #actions>
                    <UButton
                        icon="i-lucide-pencil"
                        color="neutral"
                        variant="outline"
                        :label="t('classes.rename')"
                        :disabled="archived"
                        @click="rename(schoolClass.data.value)"
                    />
                    <UButton
                        :icon="archived ? 'i-lucide-archive-restore' : 'i-lucide-archive'"
                        color="neutral"
                        variant="outline"
                        :label="archived ? t('common.unarchive') : t('common.archive')"
                        @click="setArchived(!archived)"
                    />
                </template>
            </PageHeader>
            <UAlert
                v-if="archived"
                color="warning"
                variant="subtle"
                icon="i-lucide-archive"
                :title="t('classes.isArchived')"
            />

            <section class="flex flex-col gap-3">
                <SectionTitle :count="shownCourses.length">{{ t("classes.courses") }}</SectionTitle>
                <UAlert
                    v-if="courses.error.value"
                    color="error"
                    variant="subtle"
                    :title="errorMessage(courses.error.value)"
                    :actions="[{ label: t('common.retry'), onClick: () => void courses.reload() }]"
                />
                <div v-else class="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
                    <CourseCard
                        v-for="course in shownCourses"
                        :key="course.id"
                        :course="course"
                        :actions="courseActions(course)"
                    />
                    <button
                        v-if="!archived"
                        type="button"
                        class="flex min-h-36 flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-accented text-muted transition-colors hover:border-primary hover:bg-primary/5 hover:text-primary focus-visible:outline-2 focus-visible:outline-primary"
                        @click="openCourseModal()"
                    >
                        <UIcon name="i-lucide-plus" class="size-6" />
                        <span class="font-medium">{{ t("courses.new") }}</span>
                    </button>
                </div>
                <p v-if="archived && shownCourses.length === 0" class="text-muted">
                    {{ t("courses.none") }}
                </p>
            </section>

            <section class="flex flex-col gap-3">
                <SectionTitle>{{ t("classes.students") }}</SectionTitle>
                <EmptyState icon="i-lucide-hammer" :text="t('classes.pageComingSoon')" />
            </section>
        </template>
    </AppPage>
</template>
