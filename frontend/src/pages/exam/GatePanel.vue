<script setup lang="ts">
/**
 * Before the AI grades (spec §4.4): the checklist of what confirming the pseudonymization
 * needs, each open item with a link to where it's fixed; warnings about answers that don't
 * reach the AI as drawn; samples as the AI gets them; and "Confirm pseudonymization", which
 * explains what is sent and what stays before the exam moves on to grading.
 */
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Exam } from "@/api/exams";
import {
    confirmPseudonymization,
    fetchCutProblems,
    type CutProblems,
} from "@/api/pseudonymization";
import AiSamples from "@/components/AiSamples.vue";
import InfoTip from "@/components/InfoTip.vue";
import PseudonymizationModal from "@/components/PseudonymizationModal.vue";
import { useResource } from "@/composables/useResource";
import { courseArchived } from "@/examState";
import { gateChecks, gateReady, type GateCheck } from "@/gate";
import { errorMessage } from "@/i18n";
import { paths } from "@/router/paths";

const props = defineProps<{ exam: Exam }>();
const emit = defineEmits<{ changed: [] }>();
const { t } = useI18n();
const toast = useToast();
const overlay = useOverlay();

const checks = computed<GateCheck[]>(() => gateChecks(props.exam));
const archived = computed<boolean>(() => courseArchived(props.exam.course));
const canConfirm = computed<boolean>(() => !archived.value && gateReady(props.exam));

const problems = useResource<CutProblems[]>(() => fetchCutProblems(props.exam.id));

/** Each exercise's label, and each form's first exercise (to open its check). */
const labels = computed<Map<number, string>>(
    () => new Map(props.exam.forms.flatMap((f) => f.exercises.map((e) => [e.id, e.label]))),
);
const firstExercise = computed<Map<number, number | undefined>>(
    () => new Map(props.exam.forms.map((f) => [f.id, f.exercises[0]?.id])),
);

interface Warning {
    key: string;
    text: string;
    /** The exercise whose answers from every copy show it. */
    exerciseId: number | undefined;
}

const warnings = computed<Warning[]>(() =>
    (problems.data.value ?? []).flatMap((copy) => [
        ...copy.missing.map((part) => ({
            key: `${String(copy.copy_id)}-${String(part.exercise_id)}-${String(part.page)}`,
            text: t("gate.warnings.missing", {
                copy: copy.copy_number,
                label: labels.value.get(part.exercise_id) ?? "?",
                page: part.page,
            }),
            exerciseId: part.exercise_id,
        })),
        ...(copy.extra_pages.length > 0
            ? [
                  {
                      key: `${String(copy.copy_id)}-extra`,
                      text: t(
                          "gate.warnings.extra",
                          { copy: copy.copy_number, pages: copy.extra_pages.join(", ") },
                          copy.extra_pages.length,
                      ),
                      exerciseId: firstExercise.value.get(copy.form_id),
                  },
              ]
            : []),
    ]),
);

function checkLink(exerciseId: number | undefined): string {
    const regions: string = paths.exam(props.exam.id, "regions");
    return exerciseId === undefined ? regions : `${regions}?check=${String(exerciseId)}`;
}

const busy = ref<boolean>(false);

async function confirm(): Promise<void> {
    if (!canConfirm.value || busy.value) {
        return;
    }
    const modal = overlay.create(PseudonymizationModal, { destroyOnClose: true });
    if ((await modal.open().result) !== true) {
        return;
    }
    busy.value = true;
    try {
        await confirmPseudonymization(props.exam.id);
        toast.add({ title: t("gate.confirmed"), icon: "i-lucide-shield-check" });
    } catch (error: unknown) {
        toast.add({ title: errorMessage(error), color: "error", icon: "i-lucide-circle-alert" });
    } finally {
        busy.value = false;
        emit("changed");
    }
}
</script>

<template>
    <div class="flex flex-col gap-10">
        <section class="flex flex-col gap-6 rounded-xl border border-default p-6" data-gate>
            <h2 class="flex items-center gap-2 text-lg font-semibold text-highlighted">
                {{ t("gate.title") }}
                <InfoTip :text="t('gate.intro')" />
            </h2>

            <ul class="flex flex-col gap-2.5">
                <li
                    v-for="check in checks"
                    :key="check.key"
                    class="flex flex-wrap items-center gap-x-2.5 gap-y-1"
                    :data-check="check.key"
                    :data-ok="check.ok"
                >
                    <UIcon
                        :name="check.ok ? 'i-lucide-circle-check' : 'i-lucide-circle-x'"
                        :class="['size-5 shrink-0', check.ok ? 'text-success' : 'text-error']"
                    />
                    <span :class="check.ok ? 'text-toned' : 'text-highlighted'">
                        {{ t(`gate.checks.${check.key}`, { n: check.n }, check.n) }}
                    </span>
                    <UButton
                        v-if="!check.ok"
                        :to="paths.exam(exam.id, check.step)"
                        color="neutral"
                        variant="link"
                        size="sm"
                        class="p-0"
                        trailing-icon="i-lucide-arrow-right"
                        :label="t('gate.goTo', { step: t(`steps.${check.step}`) })"
                    />
                </li>
            </ul>

            <UAlert
                v-if="warnings.length > 0"
                color="warning"
                variant="subtle"
                icon="i-lucide-triangle-alert"
                :title="t('gate.warnings.title')"
                data-cut-warnings
            >
                <template #description>
                    <p class="mb-2">{{ t("gate.warnings.description") }}</p>
                    <ul class="flex flex-col gap-1">
                        <li
                            v-for="warning in warnings"
                            :key="warning.key"
                            class="flex flex-wrap items-center gap-x-2"
                        >
                            <span>{{ warning.text }}</span>
                            <UButton
                                :to="checkLink(warning.exerciseId)"
                                color="warning"
                                variant="link"
                                size="sm"
                                class="p-0"
                                trailing-icon="i-lucide-arrow-right"
                                :label="t('gate.warnings.check')"
                            />
                        </li>
                    </ul>
                </template>
            </UAlert>

            <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
                <UButton
                    icon="i-lucide-shield-check"
                    size="lg"
                    :label="t('gate.confirm')"
                    :color="canConfirm ? 'primary' : 'neutral'"
                    :variant="canConfirm ? 'solid' : 'subtle'"
                    :disabled="!canConfirm"
                    :loading="busy"
                    data-confirm-pseudonymization
                    @click="confirm"
                />
                <span v-if="!archived && !canConfirm" class="text-sm text-muted">{{
                    t("gate.notReady")
                }}</span>
            </div>
        </section>

        <AiSamples :exam="exam" />
    </div>
</template>
