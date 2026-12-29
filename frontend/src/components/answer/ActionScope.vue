<script setup lang="ts">
/** Whom an action about an observation is for: every answer to the exercise, or only those
 * ticked in the comparison. Each says what it means (and costs). */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Scope } from "@/composables/useActionScope";

const props = defineProps<{
    /** Answers ticked; with none, only everyone can be chosen. */
    picked: number;
    everyoneHint: string;
    pickedHint: string;
}>();
const scope = defineModel<Scope>({ required: true });

const { t } = useI18n();

const items = computed(() => [
    {
        value: "everyone",
        label: t("observationActions.everyone"),
        description: props.everyoneHint,
    },
    {
        value: "picked",
        label: t("observationActions.picked", { n: props.picked }, props.picked),
        description: props.picked > 0 ? props.pickedHint : t("observationActions.nonePicked"),
        disabled: props.picked === 0,
    },
]);
</script>

<template>
    <URadioGroup
        v-model="scope"
        :items="items"
        :legend="t('observationActions.whom')"
        variant="card"
        size="sm"
        :ui="{ fieldset: 'grid gap-2 sm:grid-cols-2' }"
        data-scope
    />
</template>
