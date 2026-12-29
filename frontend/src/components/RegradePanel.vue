<script setup lang="ts">
/**
 * Contested answers to grade again, one after the other: the exercise with its sample solution,
 * the student's answer and reason, and an empty form for the points. Nothing of the old result
 * and no name is shown. "Save and next" goes to the next open one, and closes after the last.
 */
import { useToast } from "@nuxt/ui/composables";
import { useMediaQuery } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { OwnGrade } from "@/api/review";
import { fetchVeto, regradeVeto, type VetoAnswer, type VetoItem, type Vetoes } from "@/api/vetoes";
import AnswerPictures from "@/components/answer/AnswerPictures.vue";
import ExerciseAside from "@/components/answer/ExerciseAside.vue";
import OwnGradeForm from "@/components/answer/OwnGradeForm.vue";
import { FORM_ID } from "@/components/answer/panelForm";
import { useConfirm } from "@/composables/useConfirm";
import { usePanelKeys } from "@/composables/usePanelKeys";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";

const props = defineProps<{
    /** Those that can be graded (again), in their order. */
    items: VetoItem[];
}>();
/** The id of the item shown; undefined: closed. */
const shown = defineModel<number | undefined>("shown");
const emit = defineEmits<{ graded: [vetoes: Vetoes] }>();

const { t } = useI18n();
const toast = useToast();
const confirm = useConfirm();
const wide = useMediaQuery("(min-width: 80rem)");

const answer = useResource<VetoAnswer | null>(() =>
    shown.value === undefined ? Promise.resolve(null) : fetchVeto(shown.value),
);
/** Something is typed that isn't saved. */
const edited = ref<boolean>(false);
watch(shown, () => {
    answer.data.value = undefined; // not the last answer meanwhile
    edited.value = false;
    void answer.reload();
});

const index = computed<number>(() => props.items.findIndex((item) => item.id === shown.value));
const item = computed<VetoItem | undefined>(() => props.items[index.value]);

const detail = computed(() => {
    const found = answer.data.value;
    return (
        found && {
            grade: null,
            criteria: found.criteria,
            max_points: found.max_points,
            point_step: found.point_step,
            own_grade: found.given && { ...found.given, reason: null, note: "" },
        }
    );
});

async function show(id: number | undefined): Promise<void> {
    if (
        !edited.value ||
        (await confirm({
            title: t("contested.leaveTitle"),
            description: t("contested.leaveText"),
            confirmLabel: t("contested.leave"),
        }))
    ) {
        shown.value = id;
    }
}
function go(step: number): void {
    const next = props.items[index.value + step];
    if (next) {
        void show(next.id);
    }
}
const open = computed<boolean>({
    get: () => shown.value !== undefined,
    set: (value) => {
        if (!value) {
            void show(undefined);
        }
    },
});

const busy = ref<boolean>(false);
async function save(own: OwnGrade): Promise<void> {
    const id = shown.value;
    if (id === undefined || busy.value) {
        return;
    }
    busy.value = true;
    try {
        const found = await regradeVeto(id, { breakdown: own.breakdown, feedback: own.feedback });
        const later = props.items.slice(index.value + 1);
        emit("graded", found);
        const left = new Set(found.items.filter((i) => i.state === "open").map((i) => i.id));
        edited.value = false;
        // The next open one after this, else the first one left out before.
        shown.value = later.find((i) => left.has(i.id))?.id ?? [...left][0];
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        busy.value = false;
    }
}

const nothing = (): void => undefined;
usePanelKeys(() => (open.value ? "form" : undefined), {
    closeForm: () => void show(undefined),
    go: nothing,
    toggleAside: nothing,
    main: nothing,
    openForm: nothing,
    takeBack: nothing,
});
</script>

<template>
    <USlideover
        v-model:open="open"
        :title="
            item
                ? t('results.answerTitle', { copy: item.copy_number, label: item.exercise_label })
                : ''
        "
        :description="item?.exercise_title ?? t('contested.regradeHint')"
        :dismissible="false"
        :ui="{
            content: wide ? 'sm:max-w-[min(120rem,calc(100vw-3rem))]' : 'sm:max-w-6xl',
            body: 'scrollbar-none',
            wrapper: 'min-w-0 flex-1',
            close: 'static',
        }"
    >
        <template #actions>
            <div class="ms-6 me-1.5 flex shrink-0 items-center gap-1 border-e border-default pe-3">
                <span class="me-2 text-sm text-muted tabular-nums">{{
                    t("results.position", { n: index + 1, of: items.length })
                }}</span>
                <UButton
                    icon="i-lucide-chevron-left"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index <= 0 || busy"
                    :aria-label="t('results.previous')"
                    data-previous
                    @click="go(-1)"
                />
                <UButton
                    icon="i-lucide-chevron-right"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :disabled="index < 0 || index >= items.length - 1 || busy"
                    :aria-label="t('results.next')"
                    data-next
                    @click="go(1)"
                />
            </div>
        </template>
        <template #body>
            <div
                class="grid items-start gap-6"
                :class="{ 'grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]': wide }"
            >
                <ExerciseAside
                    v-if="item"
                    :exercise-id="item.exercise_id"
                    :class="
                        wide
                            ? 'sticky top-0 scrollbar-none max-h-[calc(100dvh-12rem)] overflow-y-auto border-e border-default py-px ps-px pe-6'
                            : 'border-b border-default pb-6'
                    "
                />
                <UAlert
                    v-if="answer.error.value"
                    color="error"
                    variant="subtle"
                    icon="i-lucide-circle-alert"
                    :title="errorMessage(answer.error.value)"
                />
                <USkeleton v-else-if="!answer.data.value || !detail" class="h-64 w-full" />
                <div v-else class="grid min-w-0 items-start gap-6 lg:grid-cols-2">
                    <AnswerPictures
                        class="order-2 lg:sticky lg:top-0 lg:order-1"
                        :answer="answer.data.value"
                        :label="item?.exercise_label ?? ''"
                    />
                    <div class="order-1 flex min-w-0 flex-col gap-6 lg:order-2">
                        <section class="flex flex-col gap-2 rounded-lg bg-elevated px-4 py-3">
                            <h3 class="font-semibold text-highlighted">
                                {{ t("contested.reason") }}
                            </h3>
                            <p
                                class="break-words whitespace-pre-line text-toned"
                                data-student-reason
                            >
                                {{ answer.data.value.reason }}
                            </p>
                        </section>
                        <OwnGradeForm
                            :key="answer.data.value.id"
                            :detail="detail"
                            reply
                            @save="save"
                            @edited="edited = true"
                        />
                    </div>
                </div>
            </div>
        </template>
        <template #footer>
            <div class="flex w-full items-center justify-end gap-2">
                <UButton
                    color="neutral"
                    variant="ghost"
                    :label="t('common.cancel')"
                    data-cancel
                    @click="show(undefined)"
                >
                    <template #trailing><UKbd value="escape" size="sm" /></template>
                </UButton>
                <UButton
                    type="submit"
                    :form="FORM_ID"
                    icon="i-lucide-check"
                    :label="t('contested.saveNext')"
                    :loading="busy"
                    :disabled="!detail"
                    data-save-regrade
                >
                    <template #trailing>
                        <UKbd value="meta" size="sm" /><UKbd value="enter" size="sm" />
                    </template>
                </UButton>
            </div>
        </template>
    </USlideover>
</template>
