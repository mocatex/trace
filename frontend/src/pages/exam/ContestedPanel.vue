<script setup lang="ts">
/**
 * What the students of a released exam contest: the import of their files (ContestedImport), and
 * the contested answers (ContestedList), to grade them again (RegradePanel).
 * Without names, and without the old points until all are graded again: then the teacher has them
 * shown beside the new ones, with the marks, and the new points count. Then the exam can be
 * finished (FinishCard); a finished one shows everyone's final results (FinalOverview), and what
 * was contested only on a click.
 */
import { useToast } from "@nuxt/ui/composables";
import { computed, nextTick, ref, useTemplateRef, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import { compareVetoes, fetchVetoes, removeVeto, type VetoItem, type Vetoes } from "@/api/vetoes";
import ContestedImport from "@/components/ContestedImport.vue";
import ContestedList from "@/components/ContestedList.vue";
import EmptyState from "@/components/EmptyState.vue";
import FinalOverview from "@/components/FinalOverview.vue";
import FinishCard from "@/components/FinishCard.vue";
import MarkBadge from "@/components/MarkBadge.vue";
import RegradePanel from "@/components/RegradePanel.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { errorMessage } from "@/i18n";

const props = defineProps<{ exam: Exam }>();
/** The exam was finished or opened again. */
const emit = defineEmits<{ moved: [] }>();

const { t } = useI18n();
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

/** A finished exam shows what was contested only on a click. */
const unfolded = ref<boolean>(false);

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
</script>

<template>
    <div ref="page" class="flex scroll-mt-6 flex-col gap-8">
        <FinalOverview v-if="exam.status === 'final'" :exam="exam" @reopened="emit('moved')" />
        <ContestedImport
            v-if="!readOnly"
            :exam-id="exam.id"
            :compact="items.length > 0"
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
        <template v-else-if="exam.status === 'final'">
            <section v-if="items.length > 0" class="flex flex-col gap-3">
                <button
                    type="button"
                    :aria-expanded="unfolded"
                    class="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-start ring-1 ring-default transition hover:bg-elevated/60 focus-visible:outline-2 focus-visible:outline-primary"
                    data-fold
                    @click="unfolded = !unfolded"
                >
                    <UIcon
                        name="i-lucide-message-square-warning"
                        class="size-4 shrink-0 text-primary"
                    />
                    <span class="flex-1 font-medium text-highlighted">{{
                        t("contested.folded", { n: items.length }, items.length)
                    }}</span>
                    <UIcon
                        name="i-lucide-chevron-down"
                        class="size-4 shrink-0 text-muted transition"
                        :class="{ 'rotate-180': unfolded }"
                    />
                </button>
                <ContestedList v-if="unfolded" :items="items" read-only />
            </section>
        </template>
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
                <ContestedList
                    :items="items"
                    :read-only="readOnly"
                    @regrade="(id) => (shown = id)"
                    @remove="remove"
                />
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
                            <MarkBadge
                                v-if="mark !== null"
                                :mark="mark"
                                class="text-sm"
                                :class="{ 'opacity-60': i === 0 }"
                            />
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
