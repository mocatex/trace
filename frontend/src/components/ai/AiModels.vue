<script setup lang="ts">
/**
 * Settings → AI → Models: the model and effort for grading and for preparing exercises, chosen
 * from the list the provider gives (current models first, older ones in their own group).
 * TRACE picked the newest on first use and never switches by itself; a newer model of the same
 * kind is only offered ("Opus 5.7 is available"). Saved as soon as one is picked.
 */
import type { SelectItem } from "@nuxt/ui";
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";

import {
    chooseModel,
    fetchModels,
    type Ai,
    type ModelChoice,
    type ModelOption,
    type Models,
    type Task,
} from "@/api/ai";
import { ApiError } from "@/api/errors";
import SavedNote from "@/components/SavedNote.vue";
import SettingsSection from "@/components/SettingsSection.vue";
import { errorMessage } from "@/i18n";

const props = defineProps<{ ai: Ai }>();
const emit = defineEmits<{ changed: [ai: Ai] }>();

const i18n = useI18n();
const { t } = i18n;

const TASKS: Task[] = ["grading", "preparing"];
/** The effort a new model gets when the one chosen before isn't among its levels. */
const USUAL_EFFORT = "high";

const models = ref<Models>();
const loading = ref<boolean>(false);
/** Why the list couldn't be read: TRACE's text and the provider's own words. */
const listError = ref<{ title: string; detail: string }>();
const saving = ref<Task>();
const saved = ref<boolean>(false);
const saveError = ref<string>();

const loggedIn = computed<boolean>(
    () => props.ai.credentials !== "none" && models.value?.source !== "none",
);

/** Counts the loads, so an older answer arriving late doesn't replace a newer one. */
let loads: number = 0;

async function load(): Promise<void> {
    const mine: number = ++loads;
    loading.value = true;
    try {
        const found: Models = await fetchModels();
        if (mine === loads) {
            models.value = found;
            listError.value = undefined;
        }
    } catch (error: unknown) {
        if (mine === loads) {
            listError.value = {
                title: errorMessage(error),
                detail:
                    error instanceof ApiError && error.message !== error.code ? error.message : "",
            };
        }
    } finally {
        if (mine === loads) {
            loading.value = false;
        }
    }
}

onMounted(load);
/** Logging in or out changes what the provider lists; TRACE picking again after a login
 *  changes which newer models to offer. */
watch([() => props.ai.credentials, () => props.ai.models_from], load);

function choice(task: Task): ModelChoice | null {
    return task === "grading" ? props.ai.grading : props.ai.preparing;
}

function option(id: string | undefined): ModelOption | undefined {
    return models.value?.models.find((item) => item.id === id);
}

function selectItem(model: ModelOption): SelectItem {
    return { label: model.label, value: model.id };
}

/** Current models, then the older ones under their own label. The model chosen stays in the
 *  list even if the provider no longer lists it (Claude Code with the token lacks newer ones). */
function modelItems(task: Task): SelectItem[][] {
    const listed: ModelOption[] = models.value?.models ?? [];
    const groups: SelectItem[][] = [listed.filter((model) => !model.older).map(selectItem)];
    const older: ModelOption[] = listed.filter((model) => model.older);
    if (older.length > 0) {
        groups.push([{ type: "label", label: t("ai.models.older") }, ...older.map(selectItem)]);
    }
    const chosen: string | undefined = choice(task)?.model;
    if (chosen && !option(chosen)) {
        groups[0]?.unshift({ label: chosen, value: chosen });
    }
    return groups;
}

/** The chosen model's levels; for one the list doesn't have, every level the list knows. */
function efforts(task: Task): string[] {
    const chosen: string | undefined = choice(task)?.model;
    const found: ModelOption | undefined = option(chosen);
    if (found || !chosen) {
        return found?.efforts ?? [];
    }
    return [...new Set(models.value?.models.flatMap((model) => model.efforts) ?? [])];
}

function effortLabel(level: string): string {
    return i18n.te(`ai.effort.${level}`) ? t(`ai.effort.${level}`) : level;
}

function effortItems(task: Task): SelectItem[] {
    return efforts(task).map((level) => ({ label: effortLabel(level), value: level }));
}

/** Keeps the effort if the new model has it, else the usual one, else its highest. */
function effortFor(model: ModelOption | undefined, before: string | null): string | null {
    const levels: string[] = model?.efforts ?? [];
    if (levels.length === 0) {
        return null;
    }
    if (before && levels.includes(before)) {
        return before;
    }
    return levels.includes(USUAL_EFFORT) ? USUAL_EFFORT : (levels.at(-1) ?? null);
}

async function save(task: Task, model: string, effort: string | null): Promise<void> {
    saving.value = task;
    try {
        emit("changed", await chooseModel(task, model, effort));
        saved.value = true;
        saveError.value = undefined;
        void load(); // which newer model to offer depends on the choice
    } catch (error: unknown) {
        saved.value = false;
        saveError.value = errorMessage(error);
    } finally {
        saving.value = undefined;
    }
}

function pickModel(task: Task, model: unknown): void {
    if (typeof model === "string" && model !== choice(task)?.model) {
        void save(task, model, effortFor(option(model), choice(task)?.effort ?? null));
    }
}

function pickEffort(task: Task, effort: unknown): void {
    const current: ModelChoice | null = choice(task);
    if (current && typeof effort === "string" && effort !== current.effort) {
        void save(task, current.model, effort);
    }
}

function useNewer(task: Task, model: ModelOption): void {
    void save(task, model.id, effortFor(model, choice(task)?.effort ?? null));
}
</script>

<template>
    <SettingsSection
        :title="t('ai.models.title')"
        :hint="t('ai.models.hint')"
        icon="i-lucide-cpu"
        data-ai-models
    >
        <template #aside><SavedNote v-if="saved" /></template>

        <UAlert
            v-if="listError"
            color="error"
            variant="subtle"
            icon="i-lucide-circle-alert"
            :title="listError.title"
            data-models-error
        >
            <template v-if="listError.detail" #description>
                <p class="font-mono text-xs break-words">{{ listError.detail }}</p>
            </template>
        </UAlert>
        <UAlert v-if="saveError" color="error" variant="subtle" :title="saveError" />

        <p v-if="models && !loggedIn" class="text-sm text-muted" data-log-in-first>
            {{ t("ai.models.logInFirst") }}
        </p>

        <div v-for="task in TASKS" :key="task" class="flex flex-col gap-1.5" :data-task="task">
            <span class="text-sm font-medium text-highlighted">{{ t(`ai.models.${task}`) }}</span>
            <div class="flex flex-wrap items-center gap-2">
                <USelect
                    :model-value="choice(task)?.model"
                    :items="modelItems(task)"
                    :placeholder="t('ai.notChosen')"
                    :loading="loading || saving === task"
                    :disabled="!models || !loggedIn || saving !== undefined"
                    class="w-56"
                    :aria-label="t(`ai.models.${task}`)"
                    data-model
                    @update:model-value="(value) => pickModel(task, value)"
                />
                <USelect
                    v-if="choice(task) && efforts(task).length > 0"
                    :model-value="choice(task)?.effort ?? undefined"
                    :items="effortItems(task)"
                    :disabled="!models || !loggedIn || saving !== undefined"
                    class="w-40"
                    :aria-label="t('ai.models.effort')"
                    data-effort
                    @update:model-value="(value) => pickEffort(task, value)"
                />
            </div>
            <p
                v-if="models?.newer[task]"
                class="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm"
                data-newer
            >
                <UIcon name="i-lucide-sparkles" class="size-4 text-primary" />
                <span>{{ t("ai.models.newer", { model: models.newer[task].label }) }}</span>
                <UButton
                    :label="t('ai.models.useNewer', { model: models.newer[task].label })"
                    color="primary"
                    variant="link"
                    size="sm"
                    class="p-0"
                    :disabled="saving !== undefined"
                    data-use-newer
                    @click="useNewer(task, models.newer[task])"
                />
            </p>
            <p
                v-else-if="choice(task) && !choice(task)?.by_teacher"
                class="text-xs text-muted"
                data-picked
            >
                {{ t("ai.models.picked") }}
            </p>
        </div>

        <p v-if="models?.source === 'built_in'" class="text-sm text-muted" data-built-in-models>
            {{ t("ai.builtInModels") }}
        </p>
    </SettingsSection>
</template>
