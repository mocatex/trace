<script setup lang="ts">
/**
 * Editing a rubric draft: one card per criterion (drag to reorder) with its levels, then
 * common mistakes, accepted alternatives, the follow-on rule and notes. Changes go straight
 * into the model; saving is the parent's job (RubricSection saves as you type).
 *
 * On top: how many points are distributed (counted here, at once) and what still keeps the
 * rubric from being confirmed (`problems`, from the backend after each save). Fields with a
 * problem are marked.
 */
import type { SelectItem } from "@nuxt/ui";
import { computed, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import InfoLabel from "@/components/InfoLabel.vue";
import InfoTip from "@/components/InfoTip.vue";
import PointsInput from "@/components/PointsInput.vue";
import { useFormat } from "@/composables/useFormat";
import { useSortable } from "@/composables/useSortable";
import { moved } from "@/lists";
import {
    distributedPoints,
    levelPlace,
    newCriterion,
    problemMessage,
    problemPlaces,
    type Criterion,
    type ProblemPlaces,
    type Rubric,
    type RubricProblem,
} from "@/rubric";

const props = defineProps<{
    maxPoints: number;
    pointStep: number;
    problems: RubricProblem[];
}>();
const model = defineModel<Rubric>({ required: true });

const { t } = useI18n();
const format = useFormat();

/** Only a rubric copied from an exam that was reviewed has one (spec §4.6): shown to keep,
 * change or empty it. */
const clarified: boolean = model.value.clarification !== "";

const distributed = computed<number>(() => distributedPoints(model.value.criteria));
const places = computed<ProblemPlaces>(() => problemPlaces(props.problems));
const messages = computed<string[]>(() =>
    props.problems.map((problem) => {
        const { key, params } = problemMessage(
            problem,
            { max_points: props.maxPoints, point_step: props.pointStep },
            format.points,
        );
        return t(key, params);
    }),
);

/** The criteria to choose from for a mistake: "2 · Ausgabe …" (plain text: no backticks). */
const criterionItems = computed<SelectItem[]>(() =>
    model.value.criteria.map((criterion, index) => {
        const number: number = index + 1;
        const description: string = criterion.description.replaceAll("`", "").trim();
        return {
            label: `${String(number)} · ${description || t("rubric.criterion", { number })}`,
            value: criterion.id,
        };
    }),
);

// ---- Criteria ----

const list = useTemplateRef<HTMLElement>("list");

useSortable(list, {
    enabled: () => model.value.criteria.length > 1,
    handle: "[data-drag-handle]",
    draggable: "[data-criterion]",
    onMove: (from, to) => {
        model.value.criteria = moved(model.value.criteria, from, to);
    },
});

function addCriterion(): void {
    model.value.criteria.push(newCriterion(model.value.criteria, props.maxPoints));
}

function removeCriterion(index: number): void {
    model.value.criteria.splice(index, 1);
}

/** The first level gives the criterion's full points; the next ones start at 0. */
function addLevel(criterion: Criterion): void {
    const points: number = criterion.levels.length === 0 ? criterion.max_points : 0;
    criterion.levels.push({ points, when: "" });
}

// ---- Mistakes and alternatives ----

function addMistake(): void {
    model.value.common_mistakes.push({
        description: "",
        criterion: model.value.criteria[0]?.id ?? "",
        deduction: props.pointStep,
    });
}

function addAlternative(): void {
    model.value.accepted_alternatives.push("");
}
</script>

<template>
    <div class="flex flex-col gap-6">
        <div
            class="flex flex-col gap-1.5 rounded-xl border px-4 py-3 text-sm"
            :class="
                problems.length === 0
                    ? 'border-success/30 bg-success/5'
                    : 'border-warning/30 bg-warning/5'
            "
        >
            <p
                class="flex items-center gap-2 font-medium"
                :class="problems.length === 0 ? 'text-success' : 'text-warning'"
            >
                <UIcon
                    :name="
                        problems.length === 0 ? 'i-lucide-circle-check' : 'i-lucide-circle-alert'
                    "
                    class="size-4 shrink-0"
                />
                {{
                    t("rubric.distributed", {
                        points: format.points(distributed),
                        max: format.points(maxPoints),
                    })
                }}
                <template v-if="problems.length === 0">
                    · {{ t("rubric.readyToConfirm") }}</template
                >
            </p>
            <ul v-if="messages.length > 0" class="ms-6 flex list-disc flex-col gap-0.5 text-toned">
                <li v-for="(message, index) in messages" :key="index">{{ message }}</li>
            </ul>
        </div>

        <div ref="list" class="flex flex-col gap-3">
            <div
                v-for="(criterion, index) in model.criteria"
                :key="criterion.id"
                data-criterion
                class="flex flex-col gap-3 rounded-xl border bg-default p-4"
                :class="places.criteria.has(index) ? 'border-error/60' : 'border-default'"
            >
                <div class="flex items-center gap-2">
                    <UIcon
                        v-if="model.criteria.length > 1"
                        data-drag-handle
                        name="i-lucide-grip-vertical"
                        class="size-4 shrink-0 cursor-grab text-dimmed"
                        :title="t('common.dragToMove')"
                    />
                    <span class="text-sm font-semibold text-highlighted">
                        {{ t("rubric.criterion", { number: index + 1 }) }}
                    </span>
                    <span class="flex-1" />
                    <PointsInput
                        :model-value="criterion.max_points"
                        :step="pointStep"
                        :max="maxPoints"
                        :aria-label="t('rubric.maxPoints')"
                        @update:model-value="(value) => (criterion.max_points = value ?? 0)"
                    />
                    <UButton
                        icon="i-lucide-trash-2"
                        color="neutral"
                        variant="ghost"
                        :aria-label="t('rubric.removeCriterion')"
                        @click="removeCriterion(index)"
                    />
                </div>
                <UTextarea
                    v-model="criterion.description"
                    autoresize
                    :rows="1"
                    :placeholder="t('rubric.descriptionPlaceholder')"
                    :aria-label="t('rubric.description')"
                    class="w-full"
                />
                <div v-if="criterion.levels.length > 0" class="flex flex-col gap-2 ps-2">
                    <p class="flex items-center gap-1.5 text-xs text-muted">
                        {{ t("rubric.levels") }}
                        <InfoTip :text="t('rubric.levelsHint')" />
                    </p>
                    <div
                        v-for="(level, levelIndex) in criterion.levels"
                        :key="levelIndex"
                        class="flex items-start gap-2 rounded-lg"
                        :class="{
                            'ring-1 ring-error/60': places.levels.has(
                                levelPlace(index, levelIndex),
                            ),
                        }"
                    >
                        <PointsInput
                            :model-value="level.points"
                            :step="pointStep"
                            :max="criterion.max_points"
                            :aria-label="t('rubric.levelPoints')"
                            @update:model-value="(value) => (level.points = value ?? 0)"
                        />
                        <UTextarea
                            v-model="level.when"
                            autoresize
                            :rows="1"
                            :placeholder="t('rubric.whenPlaceholder')"
                            :aria-label="t('rubric.when')"
                            class="min-w-0 flex-1"
                        />
                        <UButton
                            icon="i-lucide-x"
                            color="neutral"
                            variant="ghost"
                            :aria-label="t('rubric.removeLevel')"
                            @click="criterion.levels.splice(levelIndex, 1)"
                        />
                    </div>
                </div>
                <div>
                    <UButton
                        icon="i-lucide-plus"
                        color="neutral"
                        variant="ghost"
                        size="sm"
                        :label="t('rubric.addLevel')"
                        @click="addLevel(criterion)"
                    />
                </div>
            </div>
        </div>
        <div>
            <UButton
                icon="i-lucide-plus"
                color="neutral"
                variant="outline"
                :label="t('rubric.addCriterion')"
                @click="addCriterion"
            />
        </div>

        <section class="flex flex-col gap-3">
            <div>
                <h3 class="flex items-center gap-1.5 text-sm font-semibold text-highlighted">
                    {{ t("rubric.mistakes") }}
                    <InfoTip :text="t('rubric.mistakesHint')" />
                </h3>
            </div>
            <div
                v-for="(mistake, index) in model.common_mistakes"
                :key="index"
                class="flex flex-col gap-2 rounded-xl border bg-default p-3"
                :class="places.mistakes.has(index) ? 'border-error/60' : 'border-default'"
            >
                <div class="flex items-center gap-2">
                    <USelect
                        v-model="mistake.criterion"
                        :items="criterionItems"
                        :placeholder="t('rubric.fromCriterion')"
                        :aria-label="t('rubric.fromCriterion')"
                        class="min-w-0 flex-1"
                    />
                    <span class="text-muted" aria-hidden="true">−</span>
                    <PointsInput
                        :model-value="mistake.deduction"
                        :step="pointStep"
                        :aria-label="t('rubric.deduction')"
                        @update:model-value="(value) => (mistake.deduction = value ?? 0)"
                    />
                    <UButton
                        icon="i-lucide-trash-2"
                        color="neutral"
                        variant="ghost"
                        :aria-label="t('rubric.removeMistake')"
                        @click="model.common_mistakes.splice(index, 1)"
                    />
                </div>
                <UTextarea
                    v-model="mistake.description"
                    autoresize
                    :rows="1"
                    :placeholder="t('rubric.mistakePlaceholder')"
                    :aria-label="t('rubric.mistake')"
                    class="w-full"
                />
            </div>
            <div>
                <UButton
                    icon="i-lucide-plus"
                    color="neutral"
                    variant="outline"
                    :label="t('rubric.addMistake')"
                    :disabled="model.criteria.length === 0"
                    @click="addMistake"
                />
            </div>
        </section>

        <section class="flex flex-col gap-3">
            <div>
                <h3 class="flex items-center gap-1.5 text-sm font-semibold text-highlighted">
                    {{ t("rubric.alternatives") }}
                    <InfoTip :text="t('rubric.alternativesHint')" />
                </h3>
            </div>
            <div
                v-for="(_, index) in model.accepted_alternatives"
                :key="index"
                class="flex items-start gap-2"
            >
                <UTextarea
                    v-model="model.accepted_alternatives[index]"
                    autoresize
                    :rows="1"
                    :placeholder="t('rubric.alternativePlaceholder')"
                    :aria-label="t('rubric.alternatives')"
                    class="min-w-0 flex-1"
                />
                <UButton
                    icon="i-lucide-x"
                    color="neutral"
                    variant="ghost"
                    :aria-label="t('rubric.removeAlternative')"
                    @click="model.accepted_alternatives.splice(index, 1)"
                />
            </div>
            <div>
                <UButton
                    icon="i-lucide-plus"
                    color="neutral"
                    variant="outline"
                    :label="t('rubric.addAlternative')"
                    @click="addAlternative"
                />
            </div>
        </section>

        <UFormField>
            <template #label>
                <InfoLabel :label="t('rubric.followOn')" :info="t('rubric.followOnHint')" />
            </template>
            <UTextarea v-model="model.follow_on_errors" autoresize :rows="2" class="w-full" />
        </UFormField>
        <UFormField>
            <template #label>
                <InfoLabel :label="t('rubric.notes')" :info="t('rubric.notesHint')" />
            </template>
            <UTextarea
                v-model="model.notes"
                autoresize
                :rows="2"
                :placeholder="t('rubric.notesPlaceholder')"
                class="w-full"
            />
        </UFormField>
        <UFormField v-if="clarified" data-clarification>
            <template #label>
                <InfoLabel
                    :label="t('rubric.clarification')"
                    :info="t('rubric.clarificationHint')"
                />
            </template>
            <UTextarea v-model="model.clarification" autoresize :rows="2" class="w-full" />
        </UFormField>
    </div>
</template>
