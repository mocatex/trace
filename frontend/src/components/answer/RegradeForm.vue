<script setup lang="ts">
/**
 * "Grade again with a comment", about an observation: the teacher says what should count, for
 * everyone (it becomes part of the rubric) or only for the ticked answers (it becomes a note on
 * each). The button is in the panel's bar.
 */
import { computed, reactive, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import type { Comparison, RegradeInput } from "@/api/review";

import ActionScope, { type Scope } from "./ActionScope.vue";
import { FORM_ID } from "./panelForm";

const props = defineProps<{
    comparison: Comparison;
    /** Sheets ticked in the comparison. */
    picked: number[];
    /** Whom it's for at first. */
    scope: Scope;
}>();
const emit = defineEmits<{ send: [input: RegradeInput] }>();

const { t } = useI18n();

const chosen = ref<Scope>(props.picked.length > 0 ? props.scope : "everyone");
const scope = computed<Scope>({
    get: () => (props.picked.length > 0 ? chosen.value : "everyone"),
    set: (value) => {
        chosen.value = value;
    },
});

/** What the rubric says already is there to change; a note is only added to. */
const before: string = props.comparison.clarification;
const texts = reactive<Record<Scope, string>>({ everyone: before, picked: "" });
watch(scope, (now, last) => {
    if (before === "") {
        texts[now] = texts[last]; // typed first, then chosen whom it's for
    }
});

const tried = ref<boolean>(false);
const error = computed<string | undefined>(() => {
    const text: string = texts[scope.value].trim();
    if (text === "") {
        return t("observationActions.commentMissing");
    }
    return scope.value === "everyone" && text === before
        ? t("errors.comment_unchanged")
        : undefined;
});

/** One call per answer, and one to compare the class again. */
function calls(answers: number): string {
    const n: number = answers + (props.comparison.compares ? 1 : 0);
    return t("observationActions.calls", { n }, n);
}

function send(): void {
    tried.value = true;
    if (error.value === undefined) {
        emit("send", {
            comment: texts[scope.value],
            sheet_ids: scope.value === "everyone" ? null : props.picked,
        });
    }
}
</script>

<template>
    <form :id="FORM_ID" class="flex flex-col gap-4" data-regrade-form @submit.prevent="send">
        <UFormField
            :label="t('observationActions.comment')"
            :help="t('observationActions.commentHelp')"
            :error="tried && error"
        >
            <UTextarea
                v-model="texts[scope]"
                :rows="3"
                autoresize
                autofocus
                :maxlength="2000"
                :placeholder="t('observationActions.commentPlaceholder')"
                class="w-full"
                data-comment
            />
        </UFormField>
        <ActionScope
            v-model="scope"
            :picked="picked.length"
            :everyone-hint="
                t('observationActions.regradeEveryone', { calls: calls(comparison.to_ai) })
            "
            :picked-hint="t('observationActions.regradePicked', { calls: calls(picked.length) })"
        />
        <p class="flex items-start gap-2 text-sm text-muted">
            <UIcon name="i-lucide-info" class="mt-0.5 size-4 shrink-0" />
            {{ t("observationActions.regradeNote") }}
        </p>
    </form>
</template>
