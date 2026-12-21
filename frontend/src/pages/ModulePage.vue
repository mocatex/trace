<script setup lang="ts">
import type { DropdownMenuItem, TableColumn } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";

import { fetchCoursesOfModule, type Course } from "@/api/courses";
import { archiveModules, fetchModule, unarchiveModules, type Module } from "@/api/modules";
import AppPage from "@/components/AppPage.vue";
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
const rows = computed<Course[]>(() => courses.data.value ?? []);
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

function actions(selected: Course[]): DropdownMenuItem[][] {
    const [first] = selected;
    if (!first) {
        return [];
    }
    const one: boolean = selected.length === 1;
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
        ],
    ];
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
                <SectionTitle :count="courses.data.value?.length">
                    {{ t("modules.courses") }}
                </SectionTitle>
                <SelectableTable
                    :rows="rows"
                    :columns="columns"
                    :selection="selection"
                    :actions="actions"
                    :loading="courses.loading.value"
                    :empty="t('modules.noCourses')"
                    kind="course"
                    @open="open"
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
