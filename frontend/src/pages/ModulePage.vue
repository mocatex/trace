<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { fetchCoursesOfModule, type Course } from "@/api/courses";
import { fetchModule, type Module } from "@/api/modules";
import AppPage from "@/components/AppPage.vue";
import KindRef from "@/components/KindRef.vue";
import ModuleModal from "@/components/ModuleModal.vue";
import PageHeader from "@/components/PageHeader.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useArchiving } from "@/composables/useArchiving";
import { useCourseActions } from "@/composables/useCourseActions";
import { useResource } from "@/composables/useResource";
import { useSelection } from "@/composables/useSelection";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { KINDS } from "@/kinds";
import { paths } from "@/router/paths";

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
const rows = computed<Course[]>(() => undo.withoutPending("course", courses.data.value ?? []));
const selection = useSelection(() => rows.value.map((c) => c.id));
const archived = computed<boolean>(() => Boolean(module.data.value?.archived_at));

/** Sorted by the server: newest term first, then by class. */
const columns = computed<TableColumn<Course>[]>(() => [
    { id: "class", header: t("courses.class") },
    { accessorKey: "term", header: t("courses.term") },
]);

function open(course: Course): void {
    void router.push(paths.course(course.id));
}

async function edit(current: Module): Promise<void> {
    const modal = overlay.create(ModuleModal, { destroyOnClose: true });
    const saved: Module | undefined = await modal.open({ module: current }).result;
    if (saved) {
        toast.add({ title: t("modules.saved", { code: saved.code }), icon: "i-lucide-check" });
        await module.reload();
    }
}

const setArchived = useArchiving("modules", module.reload);
const { openCourseModal, removeCourses, openItems } = useCourseActions(
    { moduleId: props.id },
    courses.reload,
);

/** The Delete key and the menu: courses of an archived class can't be deleted. */
async function remove(selected: Course[]): Promise<void> {
    if (selected.some(readOnly)) {
        const key = archived.value ? "errors.module_archived" : "errors.class_archived";
        toast.add({ title: t(key), color: "error", icon: "i-lucide-ban" });
        return;
    }
    await removeCourses(selected);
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
            ...openItems(first, one, "module"),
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
                onSelect: () => void remove(selected),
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
                        @click="setArchived([id], !archived)"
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
                    @delete="remove"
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
