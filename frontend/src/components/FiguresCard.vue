<script setup lang="ts">
/**
 * An exercise's figures: pictures its task and sample solution show. Unfolded by default
 * (folded, the header still shows how many, and how many aren't placed); open or closed is
 * remembered for all exercises. Added with the button or by dropping files on the card (or, while a text is
 * edited, by pasting into it); both unfold it. Each tile:
 * click shows it larger; its ⋮ menu (or right-click) inserts it into the text being edited,
 * renames it, cuts an imported one again from its page, replaces its picture or removes it. A figure no text places is marked
 * "not placed": it's shown at the end of the task.
 */
import type { DropdownMenuItem } from "@nuxt/ui";
import { useOverlay, useToast } from "@nuxt/ui/composables";
import { useLocalStorage } from "@vueuse/core";
import { computed, ref, useId, useTemplateRef } from "vue";
import { useI18n } from "vue-i18n";

import { fetchExercise, type Exercise } from "@/api/exercises";
import {
    deleteFigures,
    fetchFigureSource,
    PICTURE_TYPES,
    recutFigure,
    replaceFigurePicture,
    type Figure,
    type FigureCut,
    type FigureSource,
    type PictureOrigin,
} from "@/api/figures";
import FigureCutModal from "@/components/FigureCutModal.vue";
import FigureModal from "@/components/FigureModal.vue";
import FigureNameModal from "@/components/FigureNameModal.vue";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { useUndo } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";

/** `canInsert`: a text is being edited, so "Insert" has somewhere to go. `addPicture`: as in
 * the editor; adds the file as a figure and returns its name. */
const props = defineProps<{
    exercise: Exercise;
    changeable: boolean;
    canInsert: boolean;
    addPicture: (file: File, origin: PictureOrigin) => Promise<string | undefined>;
}>();
const emit = defineEmits<{
    changed: [exercise: Exercise];
    renamed: [old: string, name: string];
    insert: [name: string];
}>();

const { t } = useI18n();
const overlay = useOverlay();
const toast = useToast();
const undo = useUndo();

const figures = computed<Figure[]>(() => undo.withoutPending("figure", props.exercise.figures));
const unplaced = computed<number>(() => figures.value.filter((f) => !f.placed).length);

/** Unfolded or not: the same for every exercise, kept in the browser. */
const open = useLocalStorage<boolean>("trace-figures-unfolded", true);
const contentId: string = useId();

// ---- Adding: the button, or files dropped on the card ----

const chooser = useTemplateRef<HTMLInputElement>("chooser");
const adding = ref<boolean>(false);
const dropping = ref<boolean>(false);

async function addAll(files: File[]): Promise<void> {
    open.value = true; // show what is added
    adding.value = true;
    try {
        for (const file of files) {
            await props.addPicture(file, "upload"); // one after the other: names stay in order
        }
    } finally {
        adding.value = false;
    }
}

function chosen(event: Event): void {
    if (event.target instanceof HTMLInputElement) {
        const files: File[] = Array.from(event.target.files ?? []);
        event.target.value = ""; // the same file can be chosen again
        void addAll(files);
    }
}

function hasFiles(event: DragEvent): boolean {
    return props.changeable && draggingFiles(event);
}

function dragOver(event: DragEvent): void {
    if (hasFiles(event)) {
        event.preventDefault();
        dropping.value = true;
        open.value = true;
    }
}

function drop(event: DragEvent): void {
    dropping.value = false;
    if (hasFiles(event)) {
        event.preventDefault();
        void addAll(Array.from(event.dataTransfer?.files ?? []));
    }
}

// ---- One figure ----

const replacer = useTemplateRef<HTMLInputElement>("replacer");
const replacing = ref<Figure>();

function show(figure: Figure): void {
    void overlay.create(FigureModal, { destroyOnClose: true }).open({ figure }).result;
}

async function rename(figure: Figure): Promise<void> {
    const dialog = overlay.create(FigureNameModal, { destroyOnClose: true });
    const renamed: Exercise | undefined = await dialog.open({ figure }).result;
    const now: Figure | undefined = renamed?.figures.find((f) => f.id === figure.id);
    if (renamed && now) {
        emit("changed", renamed);
        emit("renamed", figure.name, now.name);
    }
}

/** Cut again from its page as drawn; Undo cuts it as it was before. */
async function recut(figure: Figure): Promise<void> {
    const dialog = overlay.create(FigureCutModal, { destroyOnClose: true });
    const drawn: FigureCut | undefined = await dialog.open({ figure }).result;
    if (!drawn) {
        return;
    }
    let before: FigureSource | undefined;
    let now: Exercise | undefined;
    await undo.changeNow({
        done: t("figures.recutDone", { name: figure.name }),
        run: async () => {
            before = await fetchFigureSource(figure.id);
            now = await recutFigure(figure.id, drawn.page, drawn.area);
        },
        undo: async () => {
            if (before) {
                now = await recutFigure(figure.id, before.page, before.area);
            }
        },
        after: async () => {
            emit("changed", now ?? (await fetchExercise(props.exercise.id)));
            now = undefined;
        },
    });
}

function chooseReplacement(figure: Figure): void {
    replacing.value = figure;
    replacer.value?.click();
}

async function replaced(event: Event): Promise<void> {
    const figure: Figure | undefined = replacing.value;
    if (!(event.target instanceof HTMLInputElement) || !figure) {
        return;
    }
    const file: File | undefined = event.target.files?.[0];
    event.target.value = "";
    if (file) {
        try {
            emit("changed", await replaceFigurePicture(figure.id, file));
        } catch (caught: unknown) {
            failed(file.name, caught);
        }
    }
}

async function remove(figure: Figure): Promise<void> {
    await undo.deleteLater({
        kind: "figure",
        ids: [figure.id],
        confirm: {
            title: t("figures.removeConfirmTitle", { name: figure.name }),
            description: t("figures.removeConfirmText"),
            confirmLabel: t("figures.remove"),
        },
        done: t("figures.removed", { name: figure.name }),
        run: deleteFigures,
        after: async () => {
            emit("changed", await fetchExercise(props.exercise.id));
        },
    });
}

function actions(figure: Figure): DropdownMenuItem[][] {
    const locked: boolean = !props.changeable;
    return [
        [
            {
                label: t("figures.insert"),
                icon: "i-lucide-text-cursor-input",
                disabled: !props.canInsert,
                onSelect: () => {
                    emit("insert", figure.name);
                },
            },
            {
                label: t("figures.show"),
                icon: "i-lucide-maximize-2",
                onSelect: () => {
                    show(figure);
                },
            },
        ],
        [
            {
                label: t("figures.rename"),
                icon: "i-lucide-pencil",
                disabled: locked,
                onSelect: () => void rename(figure),
            },
            ...(figure.recuttable
                ? [
                      {
                          label: t("figures.recut"),
                          icon: "i-lucide-crop",
                          disabled: locked,
                          onSelect: () => void recut(figure),
                      },
                  ]
                : []),
            {
                label: t("figures.replace"),
                icon: "i-lucide-replace",
                disabled: locked,
                onSelect: () => {
                    chooseReplacement(figure);
                },
            },
            {
                label: t("figures.remove"),
                icon: "i-lucide-trash-2",
                color: "error",
                disabled: locked,
                onSelect: () => void remove(figure),
            },
        ],
    ];
}

function failed(file: string, caught: unknown): void {
    toast.add({
        title: t("figures.failed", { file }),
        description: errorMessage(caught),
        color: "error",
        icon: "i-lucide-circle-alert",
    });
}
</script>

<template>
    <section
        class="rounded-xl border bg-default transition-colors"
        :class="dropping ? 'border-primary ring-2 ring-primary/30' : 'border-default'"
        @dragover="dragOver"
        @dragleave="dropping = false"
        @drop="drop"
    >
        <header class="flex items-center gap-3 px-5 py-4" :class="{ 'pb-3': open }">
            <!-- The whole title area folds and unfolds ("Add figure" stays a button of its own).
                 A heading around a button: how screen readers expect a section that folds. -->
            <h2 class="min-w-0 flex-1">
                <button
                    type="button"
                    class="flex w-full cursor-pointer items-center gap-3 rounded-lg text-start focus-visible:outline-2 focus-visible:outline-primary"
                    :aria-expanded="open"
                    :aria-controls="contentId"
                    data-figures-toggle
                    @click="open = !open"
                >
                    <span
                        class="grid size-8 shrink-0 place-items-center rounded-lg bg-elevated text-toned"
                    >
                        <UIcon name="i-lucide-image" class="size-4" />
                    </span>
                    <span class="min-w-0 flex-1">
                        <span class="flex flex-wrap items-center gap-2">
                            <span class="font-semibold text-highlighted">{{
                                t("figures.title")
                            }}</span>
                            <UBadge
                                v-if="figures.length > 0"
                                color="neutral"
                                variant="soft"
                                size="sm"
                                :label="String(figures.length)"
                            />
                            <UBadge
                                v-if="unplaced > 0"
                                color="warning"
                                variant="subtle"
                                size="sm"
                                :label="t('figures.notPlacedCount', { n: unplaced })"
                                :title="t('figures.notPlacedCountHint')"
                            />
                        </span>
                    </span>
                    <UIcon
                        name="i-lucide-chevron-down"
                        class="size-4 shrink-0 text-muted transition-transform duration-200"
                        :class="{ 'rotate-180': open }"
                    />
                </button>
            </h2>
            <UButton
                v-if="changeable"
                icon="i-lucide-image-plus"
                color="neutral"
                variant="ghost"
                :label="t('figures.add')"
                :loading="adding"
                @click="chooser?.click()"
            />
            <input
                ref="chooser"
                type="file"
                :accept="PICTURE_TYPES"
                multiple
                class="hidden"
                @change="chosen"
            />
            <input
                ref="replacer"
                type="file"
                :accept="PICTURE_TYPES"
                class="hidden"
                @change="replaced"
            />
        </header>

        <UCollapsible :id="contentId" v-model:open="open">
            <template #content>
                <div class="px-5 pb-5">
                    <p
                        v-if="figures.length === 0"
                        class="rounded-lg border border-dashed border-default p-4 text-sm text-muted"
                    >
                        {{
                            dropping
                                ? t("figures.dropHere")
                                : changeable
                                  ? t("figures.empty")
                                  : t("figures.none")
                        }}
                    </p>
                    <ul v-else class="grid grid-cols-[repeat(auto-fill,minmax(11rem,1fr))] gap-3">
                        <UContextMenu
                            v-for="figure in figures"
                            :key="figure.id"
                            :items="actions(figure)"
                        >
                            <li
                                class="flex min-w-0 flex-col overflow-hidden rounded-lg border border-default"
                                :data-figure="figure.name"
                            >
                                <button
                                    type="button"
                                    class="figure-backdrop block h-28 w-full cursor-zoom-in p-2"
                                    :aria-label="t('figures.show')"
                                    @click="show(figure)"
                                >
                                    <img
                                        :src="figure.url"
                                        :alt="figure.name"
                                        class="size-full object-contain"
                                    />
                                </button>
                                <div
                                    class="flex items-start gap-1 border-t border-default px-3 py-2"
                                >
                                    <div class="min-w-0 flex-1">
                                        <p
                                            class="truncate font-mono text-sm text-highlighted"
                                            :title="figure.name"
                                        >
                                            {{ figure.name }}
                                        </p>
                                        <p class="text-xs text-muted">
                                            <UBadge
                                                v-if="!figure.placed"
                                                color="warning"
                                                variant="subtle"
                                                size="sm"
                                                :label="t('figures.notPlaced')"
                                                :title="t('figures.notPlacedHint')"
                                            />
                                            <template v-else>{{ t("figures.placed") }}</template>
                                        </p>
                                    </div>
                                    <UDropdownMenu :items="actions(figure)">
                                        <UButton
                                            icon="i-lucide-ellipsis-vertical"
                                            color="neutral"
                                            variant="ghost"
                                            size="sm"
                                            class="-me-2"
                                            :aria-label="t('common.actions')"
                                        />
                                    </UDropdownMenu>
                                </div>
                            </li>
                        </UContextMenu>
                    </ul>
                </div>
            </template>
        </UCollapsible>
    </section>
</template>
