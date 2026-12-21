<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { deleteCourses, fetchCoursesOfModule, type Course } from "@/api/courses";
import { archiveModules, fetchModule, unarchiveModules, type Module } from "@/api/modules";
import AppPage from "@/components/AppPage.vue";
import CourseModal from "@/components/CourseModal.vue";
import KindRef from "@/components/KindRef.vue";
import ModuleModal from "@/components/ModuleModal.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useResource } from "@/composables/useResource";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";

/** One module and every class that takes or took it. */
const props = defineProps<{ id: number }>();

const { t } = useI18n();
const router = useRouter();
const toast = useToast();
const overlay = useOverlay();
const undo = useUndo();

const module = useResource(() => fetchModule(props.id));
const courses = useResource(() => fetchCoursesOfModule(props.id));
/** Courses waiting to be deleted (Undo still possible) are hidden. */
const rows = computed<Course[]>(() =>
    (courses.data.value ?? []).filter((c) => !undo.isPending("course", c.id)),
);
const selection = useSelection(() => rows.value.map((c) => c.id));
const archived = computed<boolean>(() => Boolean(module.data.value?.archived_at));

/** Sorted by the server: newest term first, then by class. */
const columns = computed<TableColumn<Course>[]>(() => [
    { id: "class", header: t("courses.class") },
    { accessorKey: "term", header: t("courses.term") },
]);

function open(course: Course): void {
    void router.push(`/courses/${String(course.id)}`);
}

async function edit(current: Module): Promise<void> {
    const modal = overlay.create(ModuleModal, { destroyOnClose: true });
    const saved: Module | undefined = await modal.open({ module: current }).result;
    if (saved) {
        toast.add({ title: t("modules.saved", { code: saved.code }), icon: "i-lucide-check" });
        await module.reload();
    }
}

async function setArchived(value: boolean): Promise<void> {
    const ids: number[] = [props.id];
    const [run, reverse] = value
        ? [archiveModules, unarchiveModules]
        : [unarchiveModules, archiveModules];
    await undo.changeNow({
        done: t(value ? "modules.archived" : "modules.unarchived", 1),
        run: () => run(ids),
        undo: () => reverse(ids),
        after: module.reload,
    });
}

/** New course of this module (no `course`), or edit one. */
async function openCourseModal(course?: Course): Promise<void> {
    const modal = overlay.create(CourseModal, { destroyOnClose: true });
    const saved: Course | undefined = await modal.open({ course, moduleId: props.id }).result;
    if (saved) {
        const key = course ? "courses.saved" : "courses.created";
        toast.add({ title: t(key, { code: saved.module.code }), icon: "i-lucide-check" });
        await courses.reload();
    }
}

async function removeCourses(selected: Course[]): Promise<void> {
    if (selected.some(readOnly)) {
        // e.g. the Delete key on a course of an archived class
        const key = archived.value ? "errors.module_archived" : "errors.class_archived";
        toast.add({ title: t(key), color: "error", icon: "i-lucide-ban" });
        return;
    }
    const ids: number[] = selected.map((c) => c.id);
    await undo.deleteLater({
        kind: "course",
        ids,
        confirm: {
            title: t("courses.confirmTitle", ids.length),
            description: t("courses.confirmText", {
                names: selected.map((c) => `${c.school_class.name} · ${c.term}`).join(", "),
            }),
            confirmLabel: t("courses.confirmButton", ids.length),
        },
        done: t("courses.deleted", ids.length),
        run: deleteCourses,
        after: courses.reload,
    });
}

/** A course can't be changed while its module or its class is archived. */
function readOnly(course: Course): boolean {
    return archived.value || course.school_class.archived_at !== null;
}

/** The menu for the selected courses (right-click and ⋮); with none selected, for the
 * list itself. Items that need exactly one course are disabled for several. */
function actions(selected: Course[]): DropdownMenuItem[][] {
    const [first] = selected;
    if (!first) {
        return archived.value
            ? []
            : [[{ label: t("courses.new"), icon: "i-lucide-plus", onSelect: newCourse }]];
    }
    const one: boolean = selected.length === 1;
    const locked: boolean = selected.some(readOnly);
    const n: number = selected.length;
    return [
        [
            {
                label: t("courses.open"),
                icon: "i-lucide-folder-open",
                disabled: !one,
                onSelect: () => {
                    open(first);
                },
            },
            {
                label: t("classes.open"),
                icon: "i-lucide-users",
                disabled: !one,
                onSelect: () => void router.push(`/classes/${String(first.school_class.id)}`),
            },
            {
                label: t("common.edit"),
                icon: "i-lucide-pencil",
                disabled: !one || locked,
                onSelect: () => void openCourseModal(first),
            },
        ],
        [
            {
                label: one ? t("common.delete") : t("common.deleteN", { n }),
                icon: "i-lucide-trash-2",
                color: "error",
                disabled: locked,
                onSelect: () => void removeCourses(selected),
            },
        ],
    ];
}

function newCourse(): void {
    void openCourseModal();
}
</script>

<template>
    <AppPage>
        <UAlert
            v-if="module.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(module.error.value)"
        />
        <template v-else-if="module.data.value">
            <PageHeader
                kind="module"
                :title="module.data.value.code"
                :subtitle="module.data.value.name"
                :trail="[
                    { label: t('nav.modules'), to: '/modules', icon: KINDS.module.icon },
                    { label: module.data.value.code },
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
                        :label="t('common.edit')"
                        :disabled="archived"
                        @click="edit(module.data.value)"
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
                :title="t('modules.isArchived')"
            />
            <section class="flex flex-col gap-3">
                <div class="flex flex-wrap items-center justify-between gap-3">
                    <SectionTitle :count="rows.length">{{ t("modules.courses") }}</SectionTitle>
                    <UButton
                        v-if="!archived"
                        icon="i-lucide-plus"
                        color="neutral"
                        variant="outline"
                        :label="t('courses.new')"
                        @click="newCourse"
                    />
                </div>
                <SelectableTable
                    :rows="rows"
                    :columns="columns"
                    :selection="selection"
                    :actions="actions"
                    :loading="courses.loading.value"
                    :empty="t('modules.noCourses')"
                    kind="course"
                    @open="open"
                    @delete="removeCourses"
                >
                    <template #class-cell="{ row }">
                        <KindRef kind="class">
                            <span class="font-medium text-highlighted">
                                {{ row.original.school_class.name }}
                            </span>
                            <UBadge
                                v-if="row.original.school_class.archived_at"
                                :label="t('common.archivedBadge')"
                                color="neutral"
                                variant="subtle"
                                size="sm"
                            />
                        </KindRef>
                    </template>
                    <template #term-cell="{ row }">
                        <UBadge :label="row.original.term" color="neutral" variant="subtle" />
                    </template>
                </SelectableTable>
            </section>
        </template>
    </AppPage>
</template>
