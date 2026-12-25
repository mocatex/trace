<script setup lang="ts">
/**
 * Whether an answer is blank (not sent to the AI, 0 points): a badge when it is, or when the
 * teacher said it isn't; nothing for an ordinary answer. Editable: a click switches it.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { Blank } from "@/api/answerSheets";
import { useFormat } from "@/composables/useFormat";

const props = defineProps<{ blank: Blank; editable: boolean; saving?: boolean }>();
const emit = defineEmits<{ change: [blank: boolean] }>();
const { t } = useI18n();
const format = useFormat();

const label = computed<string>(() => {
    if (!props.blank.is_blank) {
        return t("regions.blank.notBlankByYou");
    }
    return props.blank.blank_by_teacher ? t("regions.blank.blankByYou") : t("regions.blank.blank");
});
const help = computed<string>(() => {
    const why: string = props.blank.blank_by_teacher
        ? t(
              props.blank.is_blank
                  ? "regions.blank.helpBlankByYou"
                  : "regions.blank.helpNotBlankByYou",
          )
        : t("regions.blank.helpMeasured", { ink: format.ink(props.blank.ink ?? 0) });
    if (!props.editable) {
        return why;
    }
    return `${why} ${t(props.blank.is_blank ? "regions.blank.clickNotBlank" : "regions.blank.clickBlank")}`;
});
const icon = computed<string>(() =>
    props.blank.is_blank ? "i-lucide-circle-slash" : "i-lucide-circle-check",
);
</script>

<template>
    <UTooltip v-if="blank.is_blank || blank.blank_by_teacher" :text="help">
        <UButton
            v-if="editable"
            size="xs"
            :color="blank.is_blank ? 'warning' : 'neutral'"
            variant="subtle"
            :icon="icon"
            :label="label"
            :loading="saving"
            :aria-label="help"
            data-blank
            @click="emit('change', !blank.is_blank)"
        />
        <UBadge
            v-else
            size="md"
            :color="blank.is_blank ? 'warning' : 'neutral'"
            variant="subtle"
            :icon="icon"
            :label="label"
            :aria-label="help"
            data-blank
        />
    </UTooltip>
</template>
