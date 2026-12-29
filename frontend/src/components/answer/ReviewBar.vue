<script setup lang="ts">
/**
 * The answer panel's bottom bar in the review: why the answer is checked or what was decided,
 * and the buttons with their keys; for an observation, what can be done about it. While a form
 * is open: Cancel and its button.
 */
import { computed } from "vue";
import { useI18n } from "vue-i18n";

import type { AnswerDetail } from "@/api/grading";
import type { ReviewItem } from "@/api/review";
import type { MainAction, OpenForm } from "@/composables/useReviewing";

import { FORM_ID } from "./panelForm";

const props = defineProps<{
    /** The answer shown; undefined: an exercise's observations or blank answers. */
    detail: AnswerDetail | undefined;
    item: ReviewItem | undefined;
    main: MainAction | undefined;
    /** Blank answers to confirm. */
    blank: number;
    /** An observation is shown. */
    observing: boolean;
    form: OpenForm | undefined;
    busy: boolean;
    /** The approval of what is shown, or the last decision; undefined: nothing. */
    canTakeBack: "shown" | "last" | undefined;
    /** After saving, the next open answer comes up. */
    goOn: boolean;
}>();
const emit = defineEmits<{ main: []; open: [form: OpenForm]; takeBack: []; cancel: [] }>();

const { t } = useI18n();

/** Enter's button; own points have theirs already, highlighted then. */
const mainButton = computed<{ icon: string; label: string } | undefined>(() => {
    switch (props.main) {
        case "approve":
            return {
                icon: "i-lucide-check",
                label: t(props.detail?.own_grade ? "review.approveOwn" : "review.approve"),
            };
        case "seen":
            return { icon: "i-lucide-check", label: t("observationActions.nothing") };
        case "blank":
            return {
                icon: "i-lucide-check",
                label: t("review.confirmBlank", { n: props.blank }, props.blank),
            };
        case "next":
            return { icon: "i-lucide-arrow-right", label: t("review.nextOpen") };
        default:
            return undefined;
    }
});

/** The open form's button. */
const submit = computed<{ icon: string; label: string }>(() => {
    switch (props.form) {
        case "regrade":
            return { icon: "i-lucide-refresh-cw", label: t("observationActions.send") };
        case "points":
            return { icon: "i-lucide-check", label: t("observationActions.give") };
        default:
            return {
                icon: "i-lucide-check",
                label: props.goOn ? t("review.saveAndGoOn") : t("common.save"),
            };
    }
});

const line = computed<{ icon: string; text: string; class: string } | undefined>(() => {
    if (props.detail?.own_grade && props.item?.state !== "open") {
        return { icon: "i-lucide-pen-line", text: t("review.ownCounts"), class: "text-primary" };
    }
    if (props.item?.state === "approved") {
        return { icon: "i-lucide-check", text: t("review.approved"), class: "text-primary" };
    }
    if (props.detail?.answer.state === "stale") {
        return { icon: "i-lucide-history", text: t("review.stale"), class: "text-muted" };
    }
    if (props.item && props.detail?.answer.state === "blank") {
        return { icon: "i-lucide-circle-slash", text: t("review.why.blank"), class: "text-muted" };
    }
    switch (props.item?.reason) {
        case "flag":
            return { icon: "i-lucide-flag", text: t("review.why.flag"), class: "text-muted" };
        case "consistency":
            return {
                icon: "i-lucide-scale",
                text: t("review.why.consistency"),
                class: "text-muted",
            };
        case "sample":
            return { icon: "i-lucide-dices", text: t("review.why.sample"), class: "text-muted" };
        default:
            return undefined;
    }
});
</script>

<template>
    <div class="flex w-full flex-wrap items-center gap-2" data-review-bar>
        <template v-if="form">
            <UButton
                class="ms-auto"
                color="neutral"
                variant="ghost"
                :label="t('common.cancel')"
                data-cancel-own
                @click="emit('cancel')"
            >
                <template #trailing><UKbd value="escape" size="sm" /></template>
            </UButton>
            <UButton
                type="submit"
                :form="FORM_ID"
                :icon="submit.icon"
                :label="submit.label"
                :loading="busy"
                data-save-own
            >
                <template #trailing>
                    <UKbd value="meta" size="sm" /><UKbd value="enter" size="sm" />
                </template>
            </UButton>
        </template>
        <template v-else>
            <p
                v-if="line"
                class="flex items-center gap-2 text-sm font-medium"
                :class="line.class"
                data-review-line
            >
                <UIcon :name="line.icon" class="size-4 shrink-0" />{{ line.text }}
            </p>
            <span class="ms-auto" />
            <UButton
                v-if="canTakeBack"
                color="neutral"
                variant="ghost"
                icon="i-lucide-undo-2"
                :label="canTakeBack === 'shown' ? t('review.takeBack') : t('review.undoLast')"
                :disabled="busy"
                data-take-back
                @click="emit('takeBack')"
            >
                <template #trailing><UKbd value="Z" size="sm" /></template>
            </UButton>
            <UButton
                v-if="detail?.grade"
                :color="main === 'own' ? 'primary' : 'neutral'"
                :variant="main === 'own' ? 'solid' : 'outline'"
                icon="i-lucide-pen-line"
                :label="detail.own_grade ? t('review.changeOwn') : t('review.enterOwn')"
                :disabled="busy"
                data-own
                @click="emit('open', 'own')"
            >
                <template #trailing><UKbd value="E" size="sm" /></template>
            </UButton>
            <template v-if="observing">
                <UButton
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-star"
                    :label="t('observationActions.points')"
                    :disabled="busy"
                    data-give-points
                    @click="emit('open', 'points')"
                >
                    <template #trailing><UKbd value="P" size="sm" /></template>
                </UButton>
                <UButton
                    color="neutral"
                    variant="outline"
                    icon="i-lucide-refresh-cw"
                    :label="t('observationActions.regrade')"
                    :disabled="busy"
                    data-regrade
                    @click="emit('open', 'regrade')"
                >
                    <template #trailing><UKbd value="G" size="sm" /></template>
                </UButton>
            </template>
            <UButton
                v-if="mainButton"
                :icon="mainButton.icon"
                :label="mainButton.label"
                :loading="busy"
                :data-main="main"
                @click="emit('main')"
            >
                <template #trailing><UKbd value="enter" size="sm" /></template>
            </UButton>
        </template>
    </div>
</template>
