<script setup lang="ts">
/**
 * The fake grader's options (Settings → AI provider, only while TRACE runs with it): how it
 * behaves, saved on every change and read at its next answer, so a running run can be watched
 * pausing, flagging and retrying.
 */
import { useToast } from "@nuxt/ui/composables";
import { watchDebounced } from "@vueuse/core";
import { ref } from "vue";
import { useI18n } from "vue-i18n";

import {
    hitUsageLimit,
    saveFakeGrader,
    type Ai,
    type FakeGrader,
    type FakeGraderInput,
} from "@/api/ai";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";

const props = defineProps<{ fake: FakeGrader }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const { t } = useI18n();
const toast = useToast();
const format = useFormat();

const form = ref<FakeGraderInput>({
    delay_seconds: props.fake.delay_seconds,
    flag_percent: props.fake.flag_percent,
    invalid_percent: props.fake.invalid_percent,
});
const state = ref<"idle" | "saving" | "saved">("idle");
const error = ref<string>();

watchDebounced(
    form,
    async (value) => {
        state.value = "saving";
        try {
            emit("changed", await saveFakeGrader(value));
            state.value = "saved";
            error.value = undefined;
        } catch (caught: unknown) {
            state.value = "idle";
            error.value = errorMessage(caught);
        }
    },
    { debounce: 400, deep: true },
);

async function hitLimit(): Promise<void> {
    try {
        emit("changed", await hitUsageLimit());
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-alert" });
    }
}

/** Shown while it lasts; the note goes back to the hint once it's over (at the next load). */
function limitActive(): boolean {
    const until: string | null = props.fake.usage_limit_until;
    return until !== null && new Date(until) > new Date();
}
</script>

<template>
    <div class="flex flex-col gap-4" data-fake-grader>
        <UAlert v-if="error" color="error" variant="subtle" :title="error" />
        <div class="grid gap-4 sm:grid-cols-3">
            <UFormField :label="t('ai.fake.delay')">
                <UInputNumber
                    v-model="form.delay_seconds"
                    :min="0"
                    :max="30"
                    :step="0.5"
                    data-fake-delay
                />
            </UFormField>
            <UFormField :label="t('ai.fake.flags')">
                <UInputNumber
                    v-model="form.flag_percent"
                    :min="0"
                    :max="100"
                    :step="5"
                    data-fake-flags
                />
            </UFormField>
            <UFormField :label="t('ai.fake.broken')">
                <UInputNumber
                    v-model="form.invalid_percent"
                    :min="0"
                    :max="100"
                    :step="5"
                    data-fake-broken
                />
            </UFormField>
        </div>
        <p v-if="state === 'saved'" class="-mt-2 flex items-center gap-1 text-sm text-success">
            <UIcon name="i-lucide-check" class="size-4" />
            {{ t("ai.fake.saved") }}
        </p>
        <div class="flex flex-col gap-1">
            <div>
                <UButton
                    :label="t('ai.fake.hitLimit')"
                    icon="i-lucide-gauge"
                    color="warning"
                    variant="outline"
                    data-hit-limit
                    @click="hitLimit"
                />
            </div>
            <p class="text-sm text-muted" data-limit-note>
                {{
                    limitActive()
                        ? t("ai.fake.limitUntil", {
                              time: format.moment(fake.usage_limit_until ?? ""),
                          })
                        : t("ai.fake.hitLimitHint")
                }}
            </p>
        </div>
    </div>
</template>
