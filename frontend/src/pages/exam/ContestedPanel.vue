<script setup lang="ts">
/**
 * What the students of a released exam contest: the import of their files (ContestedImport), and
 * per student the exercises with their reasons. No points are shown: the teacher grades these
 * answers again without knowing the old ones.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { fetchVetoes, removeVeto, type VetoItem, type Vetoes } from "@/api/vetoes";
import ContestedImport from "@/components/ContestedImport.vue";
import EmptyState from "@/components/EmptyState.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { studentName } from "@/matching";

const props = defineProps<{ exam: Exam }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();

const vetoes = useResource<Vetoes>(() => fetchVetoes(props.exam.id));
const readOnly = computed<boolean>(
    () => props.exam.status === "final" || courseArchived(props.exam.course),
);

interface Student {
    copyId: number;
    name: string;
    items: VetoItem[];
}

const nameOf = (item: VetoItem): string => (item.student ? studentName(item.student) : "–");

/** The backend sorts them by student. */
const students = computed<Student[]>(() => {
    const found = new Map<number, Student>();
    for (const item of vetoes.data.value?.items ?? []) {
        const student = found.get(item.copy_id) ?? {
            copyId: item.copy_id,
            name: nameOf(item),
            items: [],
        };
        student.items.push(item);
        found.set(item.copy_id, student);
    }
    return [...found.values()];
});

async function remove(item: VetoItem): Promise<void> {
    const sure: boolean = await confirm({
        title: t("contested.removeTitle", { label: item.exercise_label }),
        description: t("contested.removeText", { name: nameOf(item) }),
        confirmLabel: t("contested.remove"),
    });
    if (!sure) {
        return;
    }
    try {
        vetoes.data.value = await removeVeto(item.id);
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await vetoes.reload();
    }
}
</script>

<template>
    <div class="flex flex-col gap-8">
        <ContestedImport
            v-if="!readOnly"
            :exam-id="exam.id"
            @imported="(found) => (vetoes.data.value = found)"
        />

        <UAlert
            v-if="vetoes.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(vetoes.error.value)"
        />
        <USkeleton v-else-if="!vetoes.data.value" class="h-40 w-full" />
        <EmptyState
            v-else-if="students.length === 0"
            icon="i-lucide-message-square-warning"
            :text="t('contested.none')"
        />
        <section v-else class="flex flex-col gap-3">
            <SectionTitle :count="vetoes.data.value.items.length" :info="t('contested.listInfo')">{{
                t("contested.list")
            }}</SectionTitle>
            <ul class="flex flex-col gap-3">
                <li
                    v-for="student in students"
                    :key="student.copyId"
                    class="rounded-lg ring-1 ring-default"
                    :data-contested="student.copyId"
                >
                    <h3
                        class="rounded-t-lg border-b border-default bg-elevated px-4 py-2 font-medium text-highlighted"
                    >
                        {{ student.name }}
                    </h3>
                    <ul class="divide-y divide-default">
                        <li
                            v-for="item in student.items"
                            :key="item.id"
                            class="flex items-start gap-4 px-4 py-3"
                            :data-item="item.id"
                        >
                            <div class="flex min-w-0 flex-1 flex-col gap-1">
                                <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                                    <span class="font-medium text-highlighted">{{
                                        t("contested.exercise", { label: item.exercise_label })
                                    }}</span>
                                    <span v-if="item.exercise_title" class="text-muted">{{
                                        item.exercise_title
                                    }}</span>
                                    <UBadge
                                        v-if="item.regraded"
                                        :label="t('contested.regraded')"
                                        color="success"
                                        variant="subtle"
                                        size="sm"
                                    />
                                    <UBadge
                                        v-if="item.late"
                                        :label="t('contested.late')"
                                        color="warning"
                                        variant="subtle"
                                        size="sm"
                                    />
                                </div>
                                <p class="text-sm break-words whitespace-pre-line text-toned">
                                    {{ item.reason }}
                                </p>
                            </div>
                            <span
                                class="shrink-0 text-xs leading-6 text-muted tabular-nums"
                                :title="t('contested.filedAt')"
                                >{{ format.moment(item.filed_at) }}</span
                            >
                            <UButton
                                v-if="!readOnly && !item.regraded"
                                icon="i-lucide-x"
                                color="neutral"
                                variant="ghost"
                                size="xs"
                                :aria-label="t('contested.remove')"
                                :title="t('contested.remove')"
                                :data-remove="item.id"
                                @click="remove(item)"
                            />
                        </li>
                    </ul>
                </li>
            </ul>
        </section>
    </div>
</template>
