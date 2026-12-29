<script setup lang="ts">
/**
 * What the students of a released exam contest: the import of their files (ContestedImport), and
 * per exercise the contested answers with their reasons, to grade them again (RegradePanel).
 * Without names, and without the old points until all are graded again: then the teacher has them
 * shown beside the new ones, with the marks, and the new points count. Then the exam can be
 * finished (FinishCard); a finished one shows everyone's final results on top (FinalOverview).
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { compareVetoes, fetchVetoes, removeVeto, type VetoItem, type Vetoes } from "@/api/vetoes";
import ContestedImport from "@/components/ContestedImport.vue";
import EmptyState from "@/components/EmptyState.vue";
import FinalOverview from "@/components/FinalOverview.vue";
import FinishCard from "@/components/FinishCard.vue";
import RegradePanel from "@/components/RegradePanel.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";
import { MARK_TEXT, markColor } from "@/markColors";

const props = defineProps<{ exam: Exam }>();
/** The exam was finished or opened again. */
const emit = defineEmits<{ moved: [] }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();

const vetoes = useResource<Vetoes>(() => fetchVetoes(props.exam.id));
const readOnly = computed<boolean>(
    () => props.exam.status === "final" || courseArchived(props.exam.course),
);

const items = computed<VetoItem[]>(() => vetoes.data.value?.items ?? []);
const openItems = computed<VetoItem[]>(() => items.value.filter((i) => i.state === "open"));
/** Those the old points aren't shown for yet: they can be graded, or corrected. */
const changeable = computed<VetoItem[]>(() => items.value.filter((i) => i.state !== "compared"));

interface Group {
    exerciseId: number;
    title: string;
    items: VetoItem[];
}
/** The backend sorts them by exercise. */
const groups = computed<Group[]>(() => {
    const found = new Map<number, Group>();
    for (const item of items.value) {
        const label: string = item.variant
            ? `${item.variant} ${item.exercise_label}`
            : item.exercise_label;
        const group = found.get(item.exercise_id) ?? {
            exerciseId: item.exercise_id,
            title: [t("contested.exercise", { label }), item.exercise_title]
                .filter(Boolean)
                .join(" · "),
            items: [],
        };
        group.items.push(item);
        found.set(item.exercise_id, group);
    }
    return [...found.values()];
});

/** Once finished, the results on top are what counts: the button was at the bottom. */
const page = useTemplateRef<HTMLElement>("page");
watch(
    () => props.exam.status,
    async (now) => {
        if (now === "final") {
            await nextTick();
            page.value?.scrollIntoView({ block: "start" });
        }
    },
);

const shown = ref<number>();

async function run(action: () => Promise<Vetoes>): Promise<void> {
    try {
        vetoes.data.value = await action();
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
        await vetoes.reload();
    }
}

async function remove(item: VetoItem): Promise<void> {
    const sure: boolean = await confirm({
        title: t("contested.removeTitle", { label: item.exercise_label }),
        description: t("contested.removeText", { copy: item.copy_number }),
        confirmLabel: t("contested.remove"),
    });
    if (sure) {
        await run(() => removeVeto(item.id));
    }
}

async function compare(): Promise<void> {
    const sure: boolean = await confirm({
        title: t("contested.compareTitle"),
        description: t("contested.compareText"),
        confirmLabel: t("contested.compare"),
    });
    if (sure) {
        await run(() => compareVetoes(props.exam.id));
    }
}

const points = (value: number | null): string => (value === null ? "–" : format.points(value));
function look({ points: change }: VetoItem): string {
    const by: number = (change?.after ?? 0) - (change?.before ?? 0);
    return by === 0 ? "text-muted" : by > 0 ? "text-success" : "text-error";
}
</script>

<template>
    <div ref="page" class="flex scroll-mt-6 flex-col gap-8">
        <FinalOverview v-if="exam.status === 'final'" :exam="exam" @reopened="emit('moved')" />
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
            v-else-if="items.length === 0"
            icon="i-lucide-message-square-warning"
            :text="t('contested.none')"
        />
        <template v-else>
            <section class="flex flex-col gap-3">
                <div class="flex flex-wrap items-center justify-between gap-3">
                    <SectionTitle :count="items.length" :info="t('contested.listInfo')">{{
                        t("contested.list")
                    }}</SectionTitle>
                    <template v-if="!readOnly">
                        <UButton
                            v-if="openItems.length > 0"
                            icon="i-lucide-pen-line"
                            :label="t('contested.start', { n: openItems.length }, openItems.length)"
                            data-start
                            @click="shown = openItems[0]?.id"
                        />
                        <UButton
                            v-else-if="changeable.length > 0"
                            icon="i-lucide-scale"
                            :label="t('contested.compare')"
                            data-compare
                            @click="compare"
                        />
                    </template>
                </div>
                <ul class="flex flex-col gap-3">
                    <li
                        v-for="group in groups"
                        :key="group.exerciseId"
                        class="rounded-lg ring-1 ring-default"
                        :data-contested="group.exerciseId"
                    >
                        <h3
                            class="rounded-t-lg border-b border-default bg-elevated px-4 py-2 font-medium text-highlighted"
                        >
                            {{ group.title }}
                        </h3>
                        <ul class="divide-y divide-default">
                            <li
                                v-for="item in group.items"
                                :key="item.id"
                                class="flex items-start gap-4 px-4 py-3"
                                :data-item="item.id"
                            >
                                <div class="flex min-w-0 flex-1 flex-col gap-1">
                                    <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
                                        <span class="font-medium text-highlighted">{{
                                            t("regions.copy", { n: item.copy_number })
                                        }}</span>
                                        <UBadge
                                            v-if="item.state === 'regraded'"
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
                                    v-if="item.points"
                                    class="shrink-0 leading-6 font-medium whitespace-nowrap tabular-nums"
                                    :class="look(item)"
                                    data-change
                                    >{{ points(item.points.before) }} →
                                    {{ points(item.points.after) }}
                                    <span class="font-normal text-muted"
                                        >/ {{ format.points(item.max_points) }}</span
                                    ></span
                                >
                                <template v-else>
                                    <span
                                        class="shrink-0 text-xs leading-6 text-muted tabular-nums"
                                        :title="t('contested.filedAt')"
                                        >{{ format.moment(item.filed_at) }}</span
                                    >
                                    <UButton
                                        v-if="!readOnly"
                                        color="neutral"
                                        variant="outline"
                                        size="xs"
                                        :label="
                                            t(
                                                item.state === 'open'
                                                    ? 'contested.regrade'
                                                    : 'contested.correct',
                                            )
                                        "
                                        :data-regrade="item.id"
                                        @click="shown = item.id"
                                    />
                                    <UButton
                                        v-if="!readOnly && item.state === 'open'"
                                        icon="i-lucide-x"
                                        color="neutral"
                                        variant="ghost"
                                        size="xs"
                                        :aria-label="t('contested.remove')"
                                        :title="t('contested.remove')"
                                        :data-remove="item.id"
                                        @click="remove(item)"
                                    />
                                </template>
                            </li>
                        </ul>
                    </li>
                </ul>
            </section>

            <section v-if="vetoes.data.value.marks.length > 0" class="flex flex-col gap-3">
                <SectionTitle :info="t('contested.marksInfo')">{{
                    t("contested.marks")
                }}</SectionTitle>
                <ul class="divide-y divide-default rounded-lg ring-1 ring-default">
                    <li
                        v-for="copy in vetoes.data.value.marks"
                        :key="copy.copy_id"
                        class="flex items-center gap-2 px-4 py-2 tabular-nums"
                        :data-mark="copy.copy_id"
                    >
                        <span class="flex-1 font-medium text-highlighted">{{
                            t("regions.copy", { n: copy.copy_number })
                        }}</span>
                        <template v-for="(mark, i) in [copy.mark.before, copy.mark.after]" :key="i">
                            <span v-if="i === 1" class="text-muted">→</span>
                            <span
                                v-if="mark !== null"
                                class="inline-block min-w-13 rounded-md px-2 py-0.5 text-center text-sm font-semibold"
                                :class="{ 'opacity-60': i === 0 }"
                                :style="{ backgroundColor: markColor(mark), color: MARK_TEXT }"
                                >{{ mark.toFixed(2) }}</span
                            >
                            <span v-else>–</span>
                        </template>
                    </li>
                </ul>
            </section>
        </template>

        <FinishCard
            v-if="!readOnly && vetoes.data.value"
            :exam="exam"
            :vetoes="vetoes.data.value"
            @finished="emit('moved')"
        />

        <RegradePanel
            v-model:shown="shown"
            :items="changeable"
            @graded="(found) => (vetoes.data.value = found)"
        />
    </div>
</template>
