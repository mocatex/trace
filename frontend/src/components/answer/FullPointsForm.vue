<script setup lang="ts">
/**
 * "Give full points", about an observation: on the whole exercise or some criteria, for everyone
 * or only the ticked answers, right away and without the AI. It says before how many answers
 * get more points. The button is in the panel's bar.
 */
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Comparison, FullPointsInput } from "@/api/review";
import { gaining } from "@/comparison";
import InlineCode from "@/components/InlineCode.vue";
import { useFormat } from "@/composables/useFormat";

import ActionScope, { type Scope } from "./ActionScope.vue";
import { FORM_ID } from "./panelForm";

const props = defineProps<{
    comparison: Comparison;
    /** Sheets ticked in the comparison. */
    picked: number[];
    /** Blank answers of the exercise (sheets). */
    blank: number[];
    /** Whom it's for at first. */
    scope: Scope;
}>();
const emit = defineEmits<{ give: [input: FullPointsInput] }>();

const { t } = useI18n();
const format = useFormat();

const chosen = ref<Scope>(props.picked.length > 0 ? props.scope : "everyone");
const scope = computed<Scope>({
    get: () => (props.picked.length > 0 ? chosen.value : "everyone"),
    set: (value) => {
        chosen.value = value;
    },
});

const all: string[] = props.comparison.criteria.map((c) => c.id);
const criteria = ref<string[]>(all.length === 1 ? all : []);
const whole = computed<boolean>({
    get: () => criteria.value.length === all.length,
    set: (on) => {
        criteria.value = on ? all : [];
    },
});
function choose(id: string, on: boolean): void {
    criteria.value = all.filter((other) => (other === id ? on : criteria.value.includes(other)));
}

const withBlank = ref<boolean>(false);
const comment = ref<string>("");

const gains = computed<number>(() => {
    const blank: boolean = scope.value === "everyone" && withBlank.value;
    const asked = props.comparison.answers.filter((a) =>
        scope.value === "picked"
            ? props.picked.includes(a.sheet_id)
            : blank || !props.blank.includes(a.sheet_id),
    );
    return gaining(asked, props.comparison, criteria.value);
});

const tried = ref<boolean>(false);
const error = computed<string | undefined>(() => {
    if (criteria.value.length === 0) {
        return t("observationActions.criteriaMissing");
    }
    return gains.value === 0 ? t("errors.nobody_gains") : undefined;
});

function give(): void {
    tried.value = true;
    if (error.value === undefined) {
        emit("give", {
            criteria: criteria.value,
            sheet_ids: scope.value === "everyone" ? null : props.picked,
            blank: scope.value === "everyone" && withBlank.value,
            comment: comment.value,
        });
    }
}

/** Enter in the sentence doesn't give points yet; ⌘/Ctrl + Enter does (the panel's key). */
function keepOpen(event: KeyboardEvent): void {
    if (event.target instanceof HTMLInputElement && !event.metaKey && !event.ctrlKey) {
        event.preventDefault();
    }
}
</script>

<template>
    <form
        :id="FORM_ID"
        class="flex flex-col gap-4"
        data-points-form
        @submit.prevent="give"
        @keydown.enter="keepOpen"
    >
        <fieldset class="flex flex-col gap-2">
            <legend class="mb-2 text-sm font-medium text-default">
                {{ t("observationActions.onWhat") }}
            </legend>
            <UCheckbox
                v-if="all.length > 1"
                v-model="whole"
                :label="t('observationActions.whole')"
                data-whole
            />
            <UCheckbox
                v-for="criterion in comparison.criteria"
                :key="criterion.id"
                :model-value="criteria.includes(criterion.id)"
                :class="{ 'ms-6': all.length > 1 }"
                :data-choose="criterion.id"
                @update:model-value="(on) => choose(criterion.id, on === true)"
            >
                <template #label>
                    <InlineCode :text="criterion.description" />
                    <span class="ms-2 font-normal text-muted tabular-nums"
                        >{{ format.points(criterion.max_points) }} {{ t("compare.pointsShort") }} ·
                        {{ t("compare.full", { n: criterion.full, of: comparison.scored }) }}</span
                    >
                </template>
            </UCheckbox>
        </fieldset>
        <ActionScope
            v-model="scope"
            :picked="picked.length"
            :everyone-hint="t('observationActions.pointsEveryone')"
            :picked-hint="t('observationActions.pointsPicked')"
        />
        <UCheckbox
            v-if="scope === 'everyone' && blank.length > 0"
            v-model="withBlank"
            :label="t('observationActions.blankToo', { n: blank.length }, blank.length)"
            data-blank-too
        />
        <UFormField
            :label="t('observationActions.sentence')"
            :hint="t('common.optional')"
            :help="t('observationActions.sentenceHelp')"
        >
            <UInput
                v-model="comment"
                :maxlength="5000"
                :placeholder="t('observationActions.sentencePlaceholder')"
                class="w-full"
                data-sentence
            />
        </UFormField>
        <p
            v-if="tried && error"
            class="flex items-start gap-2 text-sm text-error"
            data-points-error
        >
            <UIcon name="i-lucide-circle-alert" class="mt-0.5 size-4 shrink-0" />{{ error }}
        </p>
        <p
            v-else-if="criteria.length > 0"
            class="flex items-start gap-2 text-sm font-medium text-highlighted"
            data-gains
        >
            <UIcon name="i-lucide-trending-up" class="mt-0.5 size-4 shrink-0 text-primary" />
            {{ t("observationActions.gains", { n: gains }, gains) }}
        </p>
    </form>
</template>
