<script setup lang="ts">
/**
 * Markdown on the left, a live preview on the right, made by the same renderer as the
 * reports. Tab indents by four spaces, so code can be typed as it should look.
 *
 * With `addPicture`, a picture pasted (Cmd+V) or dropped into the text becomes a figure of the
 * exercise and is placed at the cursor; `insertFigure` places an existing one.
 */
import { watchDebounced } from "@vueuse/core";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";

import type { Figure, PictureOrigin } from "@/api/figures";
import { renderMarkdown } from "@/api/markdown";
import InfoTip from "@/components/InfoTip.vue";
import MarkdownView from "@/components/MarkdownView.vue";
import { draggingFiles } from "@/composables/useFileDropGuard";
import { pictureIn, placeFigure } from "@/figures";
import { errorMessage } from "@/i18n";

/** `html`: the text as HTML when editing starts, so the preview is there at once.
 * `exerciseId` and `figures`: whose figures the preview shows; when a figure is replaced,
 * renamed or removed while the text is edited, the preview is drawn again. `addPicture`: adds
 * the picture as a figure and returns its name (undefined if that failed; it has said why). */
const props = defineProps<{
    html: string;
    placeholder?: string;
    exerciseId?: number;
    figures?: readonly Figure[];
    addPicture?: (file: File, origin: PictureOrigin) => Promise<string | undefined>;
}>();
const text = defineModel<string>({ required: true });

const { t } = useI18n();

const preview = ref<string>(props.html);
const error = ref<string>();
const adding = ref<boolean>(false);
/** Where the cursor was when the field lost focus, e.g. to click "Insert" on a figure. */
let cursor: number | undefined;

/** Changes when a figure is added, renamed, replaced (new address) or removed. */
const figuresKey = computed<string>(() =>
    (props.figures ?? []).map((figure) => `${figure.name}=${figure.url}`).join("|"),
);

watchDebounced(
    [text, figuresKey],
    async ([typed]) => {
        try {
            const html: string = await renderMarkdown(typed, props.exerciseId);
            if (typed === text.value) {
                preview.value = html; // an older answer doesn't replace a newer one
                error.value = undefined;
            }
        } catch (caught: unknown) {
            error.value = errorMessage(caught);
        }
    },
    { debounce: 150 },
);

function indent(event: KeyboardEvent): void {
    if (event.target instanceof HTMLTextAreaElement) {
        const field: HTMLTextAreaElement = event.target;
        field.setRangeText("    ", field.selectionStart, field.selectionEnd, "end");
        text.value = field.value;
    }
}

function remember(event: FocusEvent): void {
    if (event.target instanceof HTMLTextAreaElement) {
        cursor = event.target.selectionStart;
    }
}

function place(name: string, at: number): void {
    const placed = placeFigure(text.value, Math.min(at, text.value.length), name);
    text.value = placed.text;
    cursor = placed.cursor;
}

/** Places a figure where the cursor was last (at the end if it never was in the text). */
function insertFigure(name: string): void {
    place(name, cursor ?? text.value.length);
}

defineExpose({ insertFigure });

/** A pasted or dropped picture: added as a figure, then placed where the cursor is. */
function takePicture(event: ClipboardEvent | DragEvent, files: FileList | undefined): void {
    const file: File | undefined = pictureIn(files);
    const add = props.addPicture;
    if (!file || !add || !(event.target instanceof HTMLTextAreaElement)) {
        return; // no picture: a normal paste
    }
    event.preventDefault();
    const at: number = event.target.selectionStart;
    adding.value = true;
    void add(file, event.type === "paste" ? "pasted" : "upload")
        .then((name) => {
            if (name !== undefined) {
                place(name, at);
            }
        })
        .finally(() => {
            adding.value = false;
        });
}

function allowDrop(event: DragEvent): void {
    if (props.addPicture && draggingFiles(event)) {
        event.preventDefault();
    }
}
</script>

<template>
    <div class="grid gap-4 lg:grid-cols-2">
        <div class="flex min-w-0 flex-col gap-1.5">
            <span
                class="flex items-center gap-1.5 text-xs font-medium tracking-wide text-muted uppercase"
            >
                {{ t("markdown.source") }}
                <InfoTip
                    :text="
                        addPicture
                            ? `${t('markdown.help')} ${t('figures.pasteHelp')}`
                            : t('markdown.help')
                    "
                />
                <span v-if="adding" class="text-primary normal-case">{{
                    t("figures.adding")
                }}</span>
            </span>
            <UTextarea
                v-model="text"
                autoresize
                :rows="10"
                :placeholder="placeholder"
                autofocus
                class="w-full"
                :ui="{ base: 'font-mono text-sm leading-relaxed' }"
                @keydown.tab.exact.prevent="indent"
                @blur="remember"
                @paste="takePicture($event, $event.clipboardData?.files)"
                @dragover="allowDrop"
                @drop="takePicture($event, $event.dataTransfer?.files)"
            />
        </div>
        <div class="flex min-w-0 flex-col gap-1.5">
            <span class="text-xs font-medium tracking-wide text-muted uppercase">
                {{ t("markdown.preview") }}
            </span>
            <div class="rounded-lg border border-dashed border-default p-4">
                <UAlert v-if="error" color="error" variant="subtle" :title="error" />
                <MarkdownView v-else :html="preview" :empty="t('markdown.emptyPreview')" />
            </div>
        </div>
    </div>
</template>
