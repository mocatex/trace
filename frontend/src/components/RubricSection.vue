<script setup lang="ts">
/**
 * The rubric of an exercise, with its versions. While the newest version is a draft, its
 * editor is open: every change is saved by itself (600 ms after the last one, one request
 * after the other, so the newest text always wins), and "Confirm" freezes it. A confirmed
 * rubric is read-only; "Change (new version)" starts a draft prefilled from it, and
 * "Discard draft" goes back. Earlier versions can be looked at in the version list.
 *
 * Every answer of the backend is passed up (`changed`), so the page's badge and the problems
 * follow. The draft being typed is replaced when another version becomes the draft, or when
 * the draft changed elsewhere (the AI filled it) while nothing typed waits to be saved.
 * "Draft with AI" asks the AI for a rubric (AiDraftModal).
 */
import type { SelectItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useDebounceFn, useEventListener, watchIgnorable } from "@vueuse/core";
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";

import { confirmRubric, discardRubricDraft, saveRubricDraft, type Exercise } from "@/api/exercises";
import AiDraftModal from "@/components/AiDraftModal.vue";
import InfoTip from "@/components/InfoTip.vue";
import RubricEditor from "@/components/RubricEditor.vue";
import RubricView from "@/components/RubricView.vue";
import { useConfirm } from "@/composables/useConfirm";
import { useFormat } from "@/composables/useFormat";
import { errorMessage } from "@/i18n";
import { copyRubric, newestFirst, type Rubric, type RubricVersion } from "@/rubric";

const props = defineProps<{ exercise: Exercise; changeable: boolean }>();
const emit = defineEmits<{ changed: [exercise: Exercise] }>();

const { t } = useI18n();
const format = useFormat();
const toast = useToast();
const confirm = useConfirm();
const overlay = useOverlay();

/** The AI drafts in the background; the page shows its progress and asks until it's done. */
async function draftWithAi(): Promise<void> {
    const dialog = overlay.create(AiDraftModal, { destroyOnClose: true });
    const started: Exercise | undefined = await dialog.open({ exercise: props.exercise }).result;
    if (started) {
        emit("changed", started);
    }
}

const SAVE_DELAY_MS = 600;

const versions = computed<RubricVersion[]>(() => newestFirst(props.exercise.rubric_versions));
const draft = computed<RubricVersion | undefined>(() =>
    versions.value.find((v) => v.confirmed_at === null),
);
const confirmed = computed<RubricVersion | undefined>(() =>
    versions.value.find((v) => v.confirmed_at !== null),
);

/** The version shown: the draft, or else the newest confirmed one, unless another is chosen. */
const selected = ref<number>();
const shown = computed<RubricVersion | undefined>(
    () => versions.value.find((v) => v.version === selected.value) ?? versions.value[0],
);
const editing = computed<boolean>(
    () => props.changeable && draft.value !== undefined && shown.value === draft.value,
);

function versionLabel(version: RubricVersion): string {
    return version.confirmed_at === null
        ? t("rubric.versionDraft", { version: version.version })
        : t("rubric.versionConfirmed", {
              version: version.version,
              date: format.day(version.confirmed_at),
          });
}

const versionItems = computed<SelectItem[]>(() =>
    versions.value.map((v) => ({ label: versionLabel(v), value: v.version })),
);

/** What the version shown is for, unless it's the one being worked on. */
const shownNote = computed<string | undefined>(() => {
    const version: RubricVersion | undefined = shown.value;
    if (!version || version === draft.value) {
        return undefined;
    }
    if (version !== confirmed.value) {
        return t("rubric.earlierVersion");
    }
    return draft.value ? t("rubric.usedUntilDraft", { version: draft.value.version }) : undefined;
});

// ---- The draft being typed, saved by itself ----

const local = ref<Rubric>();
let localVersion: number | undefined;
const pending = ref<boolean>(false);
const saving = ref<boolean>(false);
const saveError = ref<string>();

const { ignoreUpdates } = watchIgnorable(
    local,
    () => {
        pending.value = true;
        void saveSoon();
    },
    { deep: true },
);

// The draft changed elsewhere, e.g. the AI filled it: show it, unless typing waits to be saved.
watch(
    () => (draft.value ? JSON.stringify(draft.value.rubric) : undefined),
    (rubric) => {
        if (
            rubric === undefined ||
            draft.value?.version !== localVersion ||
            pending.value ||
            saving.value ||
            JSON.stringify(local.value) === rubric
        ) {
            return;
        }
        ignoreUpdates(() => {
            local.value = draft.value ? copyRubric(draft.value.rubric) : undefined;
        });
    },
);

// Another version became the draft (or none is left): start from it, show it.
watch(
    () => draft.value?.version,
    (version) => {
        if (version !== localVersion) {
            ignoreUpdates(() => {
                local.value = draft.value ? copyRubric(draft.value.rubric) : undefined;
            });
            localVersion = version;
            pending.value = false;
        }
        selected.value = version ?? confirmed.value?.version;
    },
    { immediate: true },
);

/** Saves run one after the other, so an older text can never overwrite a newer one. */
let queue: Promise<void> = Promise.resolve();

function save(): Promise<void> {
    queue = queue.then(sendPending);
    return queue;
}

const saveSoon = useDebounceFn(save, SAVE_DELAY_MS);

async function sendPending(): Promise<void> {
    if (!pending.value || !local.value) {
        return;
    }
    pending.value = false;
    saving.value = true;
    saveError.value = undefined;
    try {
        emit("changed", await saveRubricDraft(props.exercise.id, copyRubric(local.value)));
    } catch (caught: unknown) {
        pending.value = true; // tried again with the next change, or with "Try again"
        saveError.value = errorMessage(caught);
    } finally {
        saving.value = false;
    }
}

const status = computed<string>(() => {
    if (saveError.value) {
        return t("rubric.saveFailed", { message: saveError.value });
    }
    return saving.value || pending.value ? t("rubric.saving") : t("rubric.saved");
});

// Leaving the page saves first; only a failed save asks.
async function saveBeforeLeaving(): Promise<boolean> {
    await save();
    return (
        !pending.value ||
        confirm({
            title: t("rubric.leaveTitle"),
            description: t("rubric.leaveText"),
            confirmLabel: t("rubric.leave"),
        })
    );
}
onBeforeRouteLeave(saveBeforeLeaving);
onBeforeRouteUpdate(saveBeforeLeaving);
useEventListener(window, "beforeunload", (event: BeforeUnloadEvent) => {
    if (pending.value || saving.value) {
        event.preventDefault();
    }
});

// ---- Confirm, discard, new version ----

const busy = ref<boolean>(false);

async function act(run: () => Promise<Exercise>, done: string): Promise<void> {
    busy.value = true;
    try {
        emit("changed", await run());
        toast.add({ title: done, icon: "i-lucide-check" });
    } catch (caught: unknown) {
        toast.add({ title: errorMessage(caught), color: "error", icon: "i-lucide-circle-x" });
    } finally {
        busy.value = false;
    }
}

async function confirmDraft(): Promise<void> {
    const version: number | undefined = draft.value?.version;
    await save();
    if (!pending.value && version !== undefined) {
        await act(() => confirmRubric(props.exercise.id), t("rubric.confirmed", { version }));
    }
}

async function discardDraft(): Promise<void> {
    const version: number | undefined = draft.value?.version;
    const kept: number | undefined = confirmed.value?.version;
    const agreed: boolean = await confirm({
        title: t("rubric.discardTitle", { version }),
        description: t("rubric.discardText", { version: kept }),
        confirmLabel: t("rubric.discard"),
    });
    if (agreed) {
        pending.value = false; // nothing of the draft is saved any more
        await queue;
        await act(() => discardRubricDraft(props.exercise.id), t("rubric.discarded"));
    }
}

async function startNewVersion(): Promise<void> {
    const base: RubricVersion | undefined = confirmed.value;
    if (base) {
        await act(
            () => saveRubricDraft(props.exercise.id, copyRubric(base.rubric)),
            t("rubric.newVersionStarted", { version: base.version + 1 }),
        );
    }
}
</script>

<template>
    <!-- A grey work panel: clearly the grading tool, not part of the exercise's text. -->
    <section class="rounded-xl border border-default bg-elevated/80 dark:bg-elevated/50">
        <header class="flex flex-col gap-3 border-b border-default px-5 pt-4 pb-3">
            <div class="flex flex-wrap items-center gap-3">
                <span
                    class="grid size-8 shrink-0 place-items-center rounded-lg bg-default text-toned ring ring-default"
                >
                    <UIcon name="i-lucide-scale" class="size-4" />
                </span>
                <div class="min-w-0 flex-1">
                    <h2 class="flex items-center gap-2 font-semibold text-highlighted">
                        {{ t("rubric.title") }}
                        <InfoTip :text="t('rubric.caption')" />
                    </h2>
                </div>
                <UButton
                    v-if="changeable"
                    icon="i-lucide-sparkles"
                    color="neutral"
                    variant="outline"
                    size="sm"
                    :label="t('rubric.draftWithAi')"
                    :loading="exercise.ai_draft === 'waiting'"
                    :disabled="exercise.ai_draft === 'waiting'"
                    data-draft-with-ai
                    @click="draftWithAi"
                />
                <USelect
                    v-if="versions.length > 1"
                    v-model="selected"
                    :items="versionItems"
                    size="sm"
                    :aria-label="t('rubric.versions')"
                />
                <span v-else-if="shown" class="text-sm text-muted">{{ versionLabel(shown) }}</span>
            </div>
            <!-- While editing: the save status and the actions stay at the top, however long the rubric. -->
            <div v-if="editing" class="flex flex-wrap items-center gap-2">
                <span
                    class="text-sm"
                    :class="saveError ? 'text-error' : 'text-muted'"
                    aria-live="polite"
                    >{{ status }}</span
                >
                <UButton
                    v-if="saveError"
                    color="neutral"
                    variant="ghost"
                    size="sm"
                    :label="t('common.retry')"
                    @click="save"
                />
                <span class="flex-1" />
                <UButton
                    v-if="confirmed"
                    color="neutral"
                    variant="ghost"
                    :label="t('rubric.discard')"
                    :disabled="busy"
                    @click="discardDraft"
                />
                <UButton
                    icon="i-lucide-check"
                    :label="t('rubric.confirm')"
                    :loading="busy"
                    :disabled="exercise.rubric_problems.length > 0"
                    @click="confirmDraft"
                />
            </div>
            <div v-else-if="changeable && !draft && shown === confirmed" class="flex justify-end">
                <UButton
                    icon="i-lucide-pencil"
                    color="neutral"
                    variant="outline"
                    :label="t('rubric.newVersion')"
                    :loading="busy"
                    @click="startNewVersion"
                />
            </div>
        </header>

        <div class="flex flex-col gap-4 p-5">
            <UAlert
                v-if="shownNote"
                color="neutral"
                variant="subtle"
                icon="i-lucide-history"
                :title="shownNote"
            />
            <RubricEditor
                v-if="editing && local"
                v-model="local"
                :max-points="exercise.max_points"
                :point-step="exercise.point_step"
                :problems="exercise.rubric_problems"
            />
            <RubricView v-else-if="shown" :rubric="shown.rubric" />
        </div>
    </section>
</template>
