<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { fetchCourses, type Course } from "@/api/courses";
import AppPage from "@/components/AppPage.vue";
import ArchiveSwitch from "@/components/ArchiveSwitch.vue";
import KindRef from "@/components/KindRef.vue";
import PageHeader from "@/components/PageHeader.vue";
import SelectableTable from "@/components/SelectableTable.vue";
import { useArchivableList } from "@/composables/useArchivableList";
import { useCourseActions } from "@/composables/useCourseActions";
import { useSelection } from "@/composables/useSelection";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

/** All courses at a glance: newest term first, then by class and module. */
const { t } = useI18n();
const router = useRouter();

/** The courses of the active classes (default) or those of the archived classes. */
const courses = useArchivableList(fetchCourses);
const { openItems } = useCourseActions({}, courses.reload);
const tab = courses.tab;
const rows = courses.rows;
const selection = useSelection(() => rows.value.map((c) => c.id));

watch(tab, () => {
    selection.clear();
});

/** Sorted by the server: newest term first, then by class, then by module. */
const columns = computed<TableColumn<Course>[]>(() => [
    { id: "class", header: t("courses.class") },
    { id: "module", header: t("courses.module") },
    { accessorKey: "term", header: t("courses.term") },
]);

function open(course: Course): void {
    void router.push(paths.course(course.id));
}

function actions(selected: Course[]): DropdownMenuItem[][] {
    const [first] = selected;
    if (!first) {
        return [];
    }
    return [openItems(first, selected.length === 1)];
}
</script>

<template>
    <AppPage>
        <PageHeader kind="course" :title="t('nav.courses')" :subtitle="t('courses.subtitle')" />

        <ArchiveSwitch
            v-model="tab"
            :active="courses.active.data.value?.length"
            :archived="courses.archived.data.value?.length"
        />

        <UAlert
            v-if="courses.error.value"
            color="error"
            variant="subtle"
            :title="errorMessage(courses.error.value)"
            :actions="[{ label: t('common.retry'), onClick: () => void courses.reload() }]"
        />
        <SelectableTable
            v-else
            :rows="rows"
            :columns="columns"
            :selection="selection"
            :actions="actions"
            :loading="courses.loading.value"
            :empty="tab === 'archived' ? t('courses.emptyArchived') : t('courses.empty')"
            kind="course"
            @open="open"
        >
            <template #class-cell="{ row }">
                <KindRef kind="class">
                    <span class="font-medium text-highlighted">
                        {{ row.original.school_class.name }}
                    </span>
                </KindRef>
            </template>
            <template #module-cell="{ row }">
                <KindRef kind="module">
                    <span class="font-medium text-highlighted">
                        {{ row.original.module.code }}
                    </span>
                    <span class="truncate text-sm text-muted">
                        {{ row.original.module.name }}
                    </span>
                </KindRef>
            </template>
            <template #term-cell="{ row }">
                <UBadge :label="row.original.term" color="neutral" variant="subtle" />
            </template>
        </SelectableTable>
    </AppPage>
</template>
