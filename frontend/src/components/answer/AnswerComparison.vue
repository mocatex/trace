<script setup lang="ts">
/**
 * An exercise's answers side by side (spec §4.6): a column per answer with its picture (or the
 * text the AI read), a row per criterion of the rubric with the points and why, and the whole
 * class in the last column (it stays in view). At first only the answers the observation names; rows where their
 * points differ stand out. The ticked answers are those an action can be limited to.
 */
import type { TabsItem } from "@nuxt/ui";
import { useLocalStorage } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Comparison } from "@/api/review";
import { differs, pointsOn, type ComparedResult } from "@/comparison";
import InlineCode from "@/components/InlineCode.vue";
import { useFormat } from "@/composables/useFormat";
import { showNames, whose } from "@/results";
import { SWITCH_UI } from "@/switches";

const props = defineProps<{
    results: ComparedResult[];
    /** Sheets the observation names. */
    named: number[];
    comparison: Comparison;
    /** The exercise's. */
    label: string;
    maxPoints: number;
}>();
/** Sheets. */
const picked = defineModel<number[]>("picked", { required: true });
const emit = defineEmits<{ open: [sheetId: number] }>();

const { t } = useI18n();
const format = useFormat();

/** Without names (or if nobody named is left), there's only the class to show. */
const namedResults = computed<ComparedResult[]>(() =>
    props.results.filter((r) => props.named.includes(r.answer.sheet_id)),
);
const chosenView = ref<"named" | "class">("named");
const view = computed<"named" | "class">({
    get: () => (namedResults.value.length === 0 ? "class" : chosenView.value),
    set: (value) => {
        chosenView.value = value;
    },
});
const views = computed<TabsItem[]>(() => [
    { label: t("compare.named", { n: namedResults.value.length }), value: "named" },
    { label: t("compare.class", { n: props.results.length }), value: "class" },
]);
/** The class: the named ones stay first. */
const columns = computed<ComparedResult[]>(() =>
    view.value === "named"
        ? namedResults.value
        : [
              ...namedResults.value,
              ...props.results.filter((r) => !props.named.includes(r.answer.sheet_id)),
          ],
);

/** The last column stays in view while the answers scroll beside it: a solid background, the
 * same as `bg-elevated/40` looks. */
const CLASS_COLUMN: string =
    "right-0 z-10 border-s border-default bg-[color-mix(in_oklab,var(--ui-bg-elevated)_40%,var(--ui-bg))] p-3 sm:sticky";

const shows = useLocalStorage<"picture" | "text">("trace-compare-shows", "picture");
const kinds = computed<TabsItem[]>(() => [
    { label: t("compare.picture"), value: "picture" },
    { label: t("compare.text"), value: "text" },
]);

/** In the whole class nearly every row differs: that says nothing. */
function standsOut(criterionId: string): boolean {
    return view.value === "named" && differs(namedResults.value, criterionId);
}

function pick(sheetId: number, on: boolean): void {
    picked.value = on
        ? [...picked.value, sheetId]
        : picked.value.filter((other) => other !== sheetId);
}

function commentOn(result: ComparedResult, criterionId: string): string {
    return result.compared.breakdown.find((c) => c.criterion_id === criterionId)?.comment ?? "";
}
</script>

<template>
    <div class="flex flex-col gap-3" data-comparison>
        <div class="flex flex-wrap items-center justify-between gap-3">
            <UTabs
                v-if="namedResults.length > 0 && namedResults.length < results.length"
                v-model="view"
                :items="views"
                :content="false"
                variant="pill"
                color="neutral"
                size="xs"
                :ui="SWITCH_UI"
                :aria-label="t('compare.whose')"
                data-compare-view
            />
            <span v-else />
            <UTabs
                v-model="shows"
                :items="kinds"
                :content="false"
                variant="pill"
                color="neutral"
                size="xs"
                :ui="SWITCH_UI"
                :aria-label="t('compare.shows')"
                data-compare-shows
            />
        </div>

        <div class="overflow-x-auto rounded-lg ring-1 ring-default">
            <table class="w-full border-separate border-spacing-0 text-sm">
                <thead>
                    <tr class="align-bottom">
                        <th
                            class="sticky left-0 z-10 w-48 min-w-48 border-e border-b border-default bg-default p-3 text-start font-medium text-muted"
                        >
                            {{ t("compare.criterion") }}
                        </th>
                        <th
                            v-for="{ answer } in columns"
                            :key="answer.sheet_id"
                            class="min-w-56 border-b border-default p-3 text-start font-normal"
                            :data-column="answer.sheet_id"
                        >
                            <div class="flex items-center gap-2">
                                <UCheckbox
                                    :model-value="picked.includes(answer.sheet_id)"
                                    :aria-label="t('compare.pick', { n: answer.copy_number })"
                                    :data-pick="answer.sheet_id"
                                    @update:model-value="(on) => pick(answer.sheet_id, on === true)"
                                />
                                <button
                                    type="button"
                                    class="flex min-w-0 flex-1 items-baseline gap-2 rounded-sm text-start hover:text-primary focus-visible:outline-2 focus-visible:outline-primary"
                                    :aria-label="t('compare.open', { n: answer.copy_number })"
                                    :data-open="answer.sheet_id"
                                    @click="emit('open', answer.sheet_id)"
                                >
                                    <span class="shrink-0 font-medium text-highlighted">{{
                                        t("regions.copy", { n: answer.copy_number })
                                    }}</span>
                                    <span
                                        class="min-w-0 truncate text-xs text-muted"
                                        :class="{ 'font-mono': !(showNames && answer.student) }"
                                        >{{ whose(answer, showNames) }}</span
                                    >
                                </button>
                            </div>
                        </th>
                        <th
                            class="w-36 min-w-36 border-b text-start font-medium text-muted"
                            :class="CLASS_COLUMN"
                        >
                            {{ t("compare.wholeClass") }}
                        </th>
                    </tr>
                </thead>
                <tbody>
                    <tr class="align-top">
                        <th
                            class="sticky left-0 z-10 border-e border-b border-default bg-default p-3 text-start font-medium text-highlighted"
                        >
                            {{ t(shows === "text" ? "compare.textRow" : "compare.answerRow") }}
                        </th>
                        <td
                            v-for="{ answer, compared } in columns"
                            :key="answer.sheet_id"
                            class="border-b border-default p-3"
                        >
                            <pre
                                v-if="shows === 'text'"
                                class="scrollbar-none max-h-72 overflow-y-auto font-mono text-xs wrap-anywhere whitespace-pre-wrap text-default"
                                data-text
                                >{{ compared.transcription || "–" }}</pre>
                            <button
                                v-else
                                type="button"
                                class="scrollbar-none flex max-h-72 w-full flex-col gap-2 overflow-y-auto rounded-sm ring-1 ring-default hover:ring-primary focus-visible:outline-2 focus-visible:outline-primary"
                                :aria-label="t('compare.open', { n: answer.copy_number })"
                                @click="emit('open', answer.sheet_id)"
                            >
                                <template v-for="(part, index) in answer.parts" :key="index">
                                    <img
                                        v-if="part.grid_url"
                                        :src="part.grid_url"
                                        loading="lazy"
                                        class="block w-full bg-white"
                                        :alt="
                                            t('regions.check.alt', {
                                                copy: answer.copy_number,
                                                label,
                                                n: index + 1,
                                            })
                                        "
                                    />
                                </template>
                            </button>
                        </td>
                        <td class="border-b" :class="CLASS_COLUMN" />
                    </tr>
                    <tr
                        v-for="criterion in comparison.criteria"
                        :key="criterion.id"
                        class="align-top"
                        :data-criterion="criterion.id"
                        :data-differs="standsOut(criterion.id)"
                    >
                        <th
                            class="sticky left-0 z-10 border-e border-b border-default bg-default p-3 text-start font-normal"
                        >
                            <InlineCode
                                class="font-medium text-highlighted"
                                :text="criterion.description"
                            />
                            <span
                                v-if="standsOut(criterion.id)"
                                class="mt-1 flex items-center gap-1 text-xs text-warning"
                            >
                                <UIcon name="i-lucide-diff" class="size-3.5 shrink-0" />
                                {{ t("compare.differs") }}
                            </span>
                        </th>
                        <td
                            v-for="result in columns"
                            :key="result.answer.sheet_id"
                            class="border-b border-default p-3"
                            :class="{ 'bg-warning/5': standsOut(criterion.id) }"
                        >
                            <p class="font-medium text-highlighted tabular-nums">
                                {{
                                    pointsOn(result.compared, criterion.id) === undefined
                                        ? "–"
                                        : t("results.points", {
                                              points: format.points(
                                                  pointsOn(result.compared, criterion.id) ?? 0,
                                              ),
                                              max: format.points(criterion.max_points),
                                          })
                                }}
                            </p>
                            <p class="mt-0.5 text-xs text-pretty text-muted">
                                <InlineCode :text="commentOn(result, criterion.id)" />
                            </p>
                        </td>
                        <td class="border-b" :class="CLASS_COLUMN" :data-class="criterion.id">
                            <p class="text-xs text-pretty text-highlighted tabular-nums">
                                {{
                                    t("compare.full", {
                                        n: criterion.full,
                                        of: comparison.scored,
                                    })
                                }}
                            </p>
                            <p
                                v-if="criterion.mean !== null"
                                class="mt-0.5 text-xs text-muted tabular-nums"
                            >
                                {{
                                    t("compare.mean", {
                                        points: format.points(criterion.mean),
                                        max: format.points(criterion.max_points),
                                    })
                                }}
                            </p>
                        </td>
                    </tr>
                    <tr class="align-top font-medium text-highlighted tabular-nums">
                        <th
                            class="sticky left-0 z-10 border-e border-default bg-default p-3 text-start font-medium"
                        >
                            {{ t("compare.total") }}
                        </th>
                        <td v-for="{ answer } in columns" :key="answer.sheet_id" class="p-3">
                            {{
                                answer.points === null
                                    ? t("results.byHand")
                                    : t("results.points", {
                                          points: format.points(answer.points),
                                          max: format.points(maxPoints),
                                      })
                            }}
                            <span
                                v-if="answer.own"
                                class="ms-1 text-xs font-normal text-primary"
                                data-own
                                >{{ t("review.yourPoints") }}</span
                            >
                        </td>
                        <td :class="CLASS_COLUMN" />
                    </tr>
                </tbody>
            </table>
        </div>
    </div>
</template>
