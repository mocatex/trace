<script setup lang="ts">
/** The teacher's own texts in every report: a message to the class, and where contested
 * exercises are handed in. Saved while typing; `save` stores what is still on its way. */
import { useDebounceFn } from "@vueuse/core";
import { onBeforeUnmount, ref } from "vue";
import { useI18n } from "vue-i18n";

import { setReportTexts, type ReportTexts } from "@/api/reports";
import SavedNote from "@/components/SavedNote.vue";
import SectionTitle from "@/components/SectionTitle.vue";
import { errorMessage } from "@/i18n";

const props = defineProps<{ examId: number; texts: ReportTexts }>();
defineExpose({ save });

const { t } = useI18n();

type Field = keyof ReportTexts;
const FIELDS: readonly { key: Field; max: number }[] = [
    { key: "message", max: 2000 },
    { key: "hand_in", max: 500 },
];
const typedTexts = ref<ReportTexts>(textsOf(props.texts));
/** What TRACE has stored. */
const stored = ref<ReportTexts>(textsOf(props.texts));
/** The field typed in last: the one that says "Saved". */
const edited = ref<Field>();
const saved = ref<boolean>(false);
const error = ref<string>();

function textsOf({ message, hand_in }: ReportTexts): ReportTexts {
    return { message, hand_in };
}

/** False if it failed; the error shows below the fields. */
async function save(): Promise<boolean> {
    const now: ReportTexts = {
        message: typedTexts.value.message.trim(),
        hand_in: typedTexts.value.hand_in.trim(),
    };
    const before: ReportTexts = stored.value;
    if (now.message === before.message && now.hand_in === before.hand_in) {
        return true;
    }
    try {
        stored.value = textsOf(await setReportTexts(props.examId, now));
        saved.value = true;
        error.value = undefined;
        return true;
    } catch (caught: unknown) {
        saved.value = false;
        error.value = errorMessage(caught);
        return false;
    }
}

const saveSoon = useDebounceFn(save, 600);
function typed(field: Field): void {
    edited.value = field;
    saved.value = false;
    void saveSoon();
}
/** Left empty, the hand-in text is the default again: show it. */
async function left(): Promise<void> {
    await save();
    if (typedTexts.value.hand_in.trim() === "") {
        typedTexts.value.hand_in = stored.value.hand_in;
    }
}
onBeforeUnmount(() => void save());
</script>

<template>
    <div class="flex flex-col gap-3">
        <div class="grid gap-6 lg:grid-cols-2">
            <section v-for="field in FIELDS" :key="field.key" class="flex flex-col gap-3">
                <div class="flex items-center justify-between gap-3">
                    <SectionTitle :info="t(`reports.${field.key}Info`)">{{
                        t(`reports.${field.key}`)
                    }}</SectionTitle>
                    <SavedNote v-if="saved && edited === field.key" />
                </div>
                <UTextarea
                    v-model="typedTexts[field.key]"
                    :rows="2"
                    autoresize
                    :maxlength="field.max"
                    :placeholder="t(`reports.${field.key}Placeholder`)"
                    :aria-label="t(`reports.${field.key}`)"
                    class="w-full"
                    :data-text="field.key"
                    @update:model-value="typed(field.key)"
                    @blur="left"
                />
            </section>
        </div>
        <UAlert v-if="error" color="error" variant="subtle" :title="error" />
    </div>
</template>
