<script setup lang="ts">
/**
 * The outlier check: one exercise's answer from every copy of a form, cut exactly as the AI
 * gets it, so a bad cut is easy to spot. A dashed frame shows where the region ends inside
 * the picture (drawn by the page, not in the picture). What is sure to be wrong comes first:
 * a page the copy lacks. Copies with an extra page no answer covers are listed above.
 * Clicking a copy opens it in the region editor, "only this copy". Blank answers carry a badge;
 * the badge and the right-click menu switch them (`editable`).
 */
import type { DropdownMenuItem, TabsItem } from "@nuxt/ui";
import { useLocalStorage } from "@vueuse/core";
import { computed, watch } from "vue";
import { useI18n } from "vue-i18n";

import { fetchCheck, type CopyAnswer, type ExerciseCheck } from "@/api/answerSheets";
import type { ExerciseSummary } from "@/api/exams";
import BlankBadge from "@/components/BlankBadge.vue";
import EmptyState from "@/components/EmptyState.vue";
import InfoTip from "@/components/InfoTip.vue";
import { useBlankChoice } from "@/composables/useBlankChoice";
import { useResource } from "@/composables/useResource";
import { errorMessage } from "@/i18n";
import { MASK_COLOR, type Rect } from "@/regions";
import { SWITCH_UI } from "@/switches";

const props = defineProps<{
    exercises: ExerciseSummary[];
    colors: ReadonlyMap<number, string>;
    /** Each copy's number in the exam (1, 2, …), as on the Scans step. */
    numbers: ReadonlyMap<number, number>;
    /** Copies whose variant isn't known yet: they are in no form's check. */
    unknown: number;
    /** Whether answers may be marked blank or not: while the scans are open. */
    editable: boolean;
    /** Copies whose report is out: their answers stay as they are. */
    released: ReadonlySet<number>;
}>();
/** The exercise shown; kept by the page while a copy is fixed. */
const exerciseId = defineModel<number | undefined>("exerciseId");
const emit = defineEmits<{
    /** Fix this copy's regions, starting on this page. */
    open: [copyId: number, page: number];
}>();
const { t } = useI18n();

const exercise = computed<ExerciseSummary | undefined>(
    () => props.exercises.find((e) => e.id === exerciseId.value) ?? props.exercises[0],
);
const check = useResource<ExerciseCheck | null>(() =>
    exercise.value ? fetchCheck(exercise.value.id) : Promise.resolve(null),
);
watch(
    () => exercise.value?.id,
    () => {
        check.data.value = undefined; // not the last exercise's pictures meanwhile
        void check.reload();
    },
);

const tabs = computed<TabsItem[]>(() =>
    props.exercises.map((e) => ({ label: e.label, value: String(e.id) })),
);
const tab = computed<string | undefined>({
    get: () => (exercise.value ? String(exercise.value.id) : undefined),
    set: (value) => {
        exerciseId.value = Number(value);
    },
});

type GridSize = "s" | "m" | "l";
const size = useLocalStorage<GridSize>("trace-check-size", "m");
const WIDTH: Record<GridSize, string> = { s: "11rem", m: "17rem", l: "26rem" };
const sizes = computed<TabsItem[]>(() => [
    { label: "S", value: "s", "aria-label": t("scans.strip.small") },
    { label: "M", value: "m", "aria-label": t("scans.strip.medium") },
    { label: "L", value: "l", "aria-label": t("scans.strip.large") },
]);

function numberOf(copyId: number): number {
    return props.numbers.get(copyId) ?? 0;
}

/** A page the copy lacks first (sure to be wrong), then in the copies' order. */
const answers = computed<CopyAnswer[]>(() =>
    (check.data.value?.answers ?? []).toSorted(
        (a, b) =>
            Number(b.page_missing) - Number(a.page_missing) ||
            numberOf(a.copy_id) - numberOf(b.copy_id),
    ),
);
const noRegion = computed<boolean>(
    () => answers.value.length > 0 && answers.value.every((a) => a.parts.length === 0),
);
const extraPages = computed(() =>
    (check.data.value?.extra_pages ?? []).toSorted(
        (a, b) => numberOf(a.copy_id) - numberOf(b.copy_id),
    ),
);
const color = computed<string>(() =>
    exercise.value ? (props.colors.get(exercise.value.id) ?? MASK_COLOR) : MASK_COLOR,
);

function frameStyle(frame: Rect): Record<string, string> {
    return {
        left: `${String(frame.x * 100)}%`,
        top: `${String(frame.y * 100)}%`,
        width: `${String(frame.width * 100)}%`,
        height: `${String(frame.height * 100)}%`,
        borderColor: color.value,
    };
}

function open(answer: CopyAnswer): void {
    const first = answer.parts.find((p) => !p.on_copy) ?? answer.parts[0];
    emit("open", answer.copy_id, first?.page ?? 1);
}

const blanks = computed<number>(() => answers.value.filter((a) => a.is_blank).length);
const { saving, choose } = useBlankChoice();

async function setBlank(answer: CopyAnswer, blank: boolean): Promise<void> {
    const saved = await choose(answer.sheet_id, blank);
    const shown: ExerciseCheck | null | undefined = check.data.value;
    if (!saved || !shown) {
        return;
    }
    check.data.value = {
        ...shown,
        answers: shown.answers.map((a) =>
            a.sheet_id === saved.id
                ? {
                      ...a,
                      is_blank: saved.is_blank,
                      blank_by_teacher: saved.blank_by_teacher,
                      ink: saved.ink,
                  }
                : a,
        ),
    };
}

function canChange(answer: CopyAnswer): boolean {
    return props.editable && !props.released.has(answer.copy_id);
}

function menu(answer: CopyAnswer): DropdownMenuItem[][] {
    const items: DropdownMenuItem[][] = [
        [
            {
                label: t("regions.check.openCopy", { copy: numberOf(answer.copy_id) }),
                icon: "i-lucide-square-dashed-mouse-pointer",
                onSelect: () => {
                    open(answer);
                },
            },
        ],
    ];
    if (canChange(answer)) {
        items.push([
            answer.is_blank
                ? {
                      label: t("regions.blank.markNotBlank"),
                      icon: "i-lucide-circle-check",
                      onSelect: () => void setBlank(answer, false),
                  }
                : {
                      label: t("regions.blank.markBlank"),
                      icon: "i-lucide-circle-slash",
                      onSelect: () => void setBlank(answer, true),
                  },
        ]);
    }
    return items;
}
</script>

<template>
    <div class="flex flex-col gap-4" data-answer-grid>
        <div class="flex flex-wrap items-center justify-between gap-3">
            <UTabs
                v-model="tab"
                :items="tabs"
                :content="false"
                variant="link"
                :aria-label="t('regions.check.exercises')"
            />
            <UTabs
                v-model="size"
                :items="sizes"
                :content="false"
                variant="pill"
                color="neutral"
                size="sm"
                :ui="SWITCH_UI"
                :aria-label="t('regions.check.size')"
            />
        </div>
        <p v-if="exercise" class="flex items-center gap-1.5 text-sm text-muted">
            <span class="min-w-0 truncate">
                <span class="font-semibold text-highlighted">{{
                    t("regions.check.exercise", { label: exercise.label })
                }}</span>
                <span v-if="exercise.title ?? exercise.task_start">
                    · {{ exercise.title ?? exercise.task_start }}</span
                >
            </span>
            <InfoTip :text="t('regions.check.intro')" />
        </p>
        <p v-if="check.data.value && answers.length > 0" class="flex items-center gap-1.5 text-sm">
            <UIcon
                name="i-lucide-circle-slash"
                class="size-4 shrink-0"
                :class="blanks > 0 ? 'text-warning' : 'text-muted'"
            />
            <span :class="blanks > 0 ? 'text-highlighted' : 'text-muted'" data-blank-count>{{
                blanks > 0
                    ? t("regions.blank.count", { n: blanks }, blanks)
                    : t("regions.blank.none")
            }}</span>
            <InfoTip :text="t('regions.blank.how')" />
        </p>

        <UAlert
            v-if="check.error.value"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="errorMessage(check.error.value)"
        />
        <template v-else>
            <UAlert
                v-for="extra in extraPages"
                :key="extra.copy_id"
                color="warning"
                variant="subtle"
                icon="i-lucide-file-plus"
                :title="
                    t(
                        'regions.check.extraPages',
                        { copy: numberOf(extra.copy_id), pages: extra.pages.join(', ') },
                        extra.pages.length,
                    )
                "
                :actions="[
                    {
                        label: t('regions.check.openCopy', { copy: numberOf(extra.copy_id) }),
                        color: 'neutral',
                        variant: 'outline',
                        onClick: () => emit('open', extra.copy_id, extra.pages[0] ?? 1),
                    },
                ]"
                data-extra-pages
            />
            <p v-if="unknown > 0" class="text-sm text-muted">
                {{ t("regions.check.unknown", { n: unknown }, unknown) }}
            </p>
            <EmptyState
                v-if="check.data.value && answers.length === 0"
                icon="i-lucide-layout-grid"
                :text="t('regions.check.noCopies')"
            />
            <p v-else-if="noRegion" class="text-sm text-warning">
                {{ t("regions.check.noRegion") }}
            </p>

            <ul
                class="grid gap-4"
                :style="{ gridTemplateColumns: `repeat(auto-fill, minmax(${WIDTH[size]}, 1fr))` }"
            >
                <template v-if="!check.data.value">
                    <li v-for="n in 6" :key="n"><USkeleton class="aspect-[4/3] w-full" /></li>
                </template>
                <li v-for="answer in answers" v-else :key="answer.copy_id">
                    <UContextMenu :items="menu(answer)">
                        <article
                            class="relative flex flex-col gap-2 rounded-lg p-2 ring-1 transition hover:bg-elevated/60 hover:ring-primary"
                            :class="answer.is_blank ? 'ring-warning/50' : 'ring-default'"
                            :data-copy="answer.copy_id"
                        >
                            <div class="flex flex-wrap items-center gap-1.5 text-sm">
                                <!-- Covers the whole card (after:inset-0); the badge sits above it. -->
                                <button
                                    type="button"
                                    class="me-auto font-semibold text-highlighted after:absolute after:inset-0 after:rounded-lg focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:outline-primary"
                                    :aria-label="
                                        t('regions.check.open', { copy: numberOf(answer.copy_id) })
                                    "
                                    data-open
                                    @click="open(answer)"
                                >
                                    {{ t("regions.copy", { n: numberOf(answer.copy_id) }) }}
                                </button>
                                <UBadge
                                    v-if="answer.own_regions"
                                    color="neutral"
                                    variant="subtle"
                                    size="sm"
                                    icon="i-lucide-pin"
                                    :label="t('regions.check.own')"
                                />
                                <BlankBadge
                                    :blank="answer"
                                    :editable="canChange(answer)"
                                    :saving="saving === answer.sheet_id"
                                    class="relative z-10"
                                    @change="(blank) => void setBlank(answer, blank)"
                                />
                            </div>
                            <!-- pointer-events-none: a click on a picture opens the copy too. -->
                            <div
                                v-for="(part, index) in answer.parts"
                                :key="index"
                                class="pointer-events-none flex flex-col gap-1"
                            >
                                <span v-if="answer.parts.length > 1" class="text-xs text-muted">{{
                                    t("regions.aiView.part", { n: index + 1, page: part.page })
                                }}</span>
                                <span v-if="part.grid_url" class="relative block">
                                    <img
                                        :src="part.grid_url"
                                        loading="lazy"
                                        class="block w-full rounded-sm bg-white ring-1 ring-default"
                                        :alt="
                                            t('regions.check.alt', {
                                                copy: numberOf(answer.copy_id),
                                                label: exercise?.label ?? '',
                                                n: index + 1,
                                            })
                                        "
                                    />
                                    <span
                                        v-if="part.frame"
                                        class="absolute border border-dashed opacity-70"
                                        :style="frameStyle(part.frame)"
                                        data-frame
                                    />
                                </span>
                                <UBadge
                                    v-else
                                    color="error"
                                    variant="subtle"
                                    icon="i-lucide-file-x"
                                    class="self-start"
                                    :label="t('regions.check.pageMissing', { page: part.page })"
                                    data-page-missing
                                />
                            </div>
                        </article>
                    </UContextMenu>
                </li>
            </ul>
        </template>
    </div>
</template>
