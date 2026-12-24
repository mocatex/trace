import { useToast } from "@nuxt/ui/composables";
import { computed, ref, watch, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { arrangeStrip, type Scans, type StripIn } from "@/api/scans";
import { COUNTDOWN, UNDO_MS } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import {
    sameStrip,
    splitRest,
    stripFrom,
    toStripIn,
    type EditStrip,
    type StripChange,
} from "@/stripEdits";

/** A change that can be undone: the strip from before, and what the toast said. */
interface Done {
    before: StripIn;
    label: string;
}

export interface StripEdits {
    /**
     * Change the strip. `compute` gets the strip as stored when the change's turn comes
     * (changes are sent one after another), and gives the new strip, or null for no change.
     * `label` is the toast's text, with an Undo button for 10 seconds.
     */
    change: (label: string, compute: (strip: EditStrip) => StripChange | null) => void;
    /** Undo the last change (the toast's Undo, or Cmd+Z); back through all changes made since
     * the Scans step was opened. */
    undo: () => void;
    canUndo: Readonly<Ref<boolean>>;
    /** After a change in a stack split by the page count: a page of the copy just fixed, to
     * offer splitting the rest of that stack again after it. */
    offer: Readonly<Ref<number | null>>;
    /** Split the rest again (the offer's button). */
    splitAgain: () => void;
    dismissOffer: () => void;
}

/** The ids of the strip's pages: when they change, an upload came or went. */
function pagesKey(data: Scans | undefined): string {
    return data
        ? stripFrom(data)
              .map((item) => item.id)
              .toSorted((a, b) => a - b)
              .join()
        : "";
}

export function useStripEdits(
    examId: () => number,
    data: Ref<Scans | undefined>,
    reload: () => Promise<void>,
): StripEdits {
    const { t } = useI18n();
    const toast = useToast();
    const history = ref<Done[]>([]);
    const offer = ref<number | null>(null);
    /** Changes and undos run one after another, each on the strip the one before left. */
    let queue: Promise<void> = Promise.resolve();
    /** One toast at a time: a new change replaces the last one's. */
    let lastToast: string | number | undefined;

    function enqueue(step: () => Promise<void>): void {
        queue = queue.then(step);
    }

    function showToast(title: string, undoable: boolean): void {
        if (lastToast !== undefined) {
            toast.remove(lastToast);
        }
        lastToast = toast.add({
            title,
            icon: undoable ? "i-lucide-check" : "i-lucide-undo-2",
            duration: undoable ? UNDO_MS : 4000,
            ...(undoable ? COUNTDOWN : {}),
            actions: undoable
                ? [
                      {
                          label: t("common.undo"),
                          icon: "i-lucide-undo-2",
                          color: "neutral",
                          variant: "outline",
                          onClick: () => {
                              undo();
                          },
                      },
                  ]
                : [],
        }).id;
    }

    /** Sends the strip; on failure reloads, and returns false. */
    async function send(strip: StripIn): Promise<boolean> {
        try {
            data.value = await arrangeStrip(examId(), strip);
            return true;
        } catch (error: unknown) {
            const outdated: boolean = error instanceof ApiError && error.code === "strip_changed";
            toast.add({
                title: outdated ? t("scans.edit.changedMeanwhile") : errorMessage(error),
                color: outdated ? "warning" : "error",
                icon: "i-lucide-circle-alert",
            });
            if (outdated) {
                history.value = [];
            }
            offer.value = null;
            await reload();
            return false;
        }
    }

    /** Whether "split the rest again" after `anchor` would change something. */
    function worthOffering(anchor: number | null): boolean {
        const scans: Scans | undefined = data.value;
        const perCopy: number | null = scans?.pages_per_copy ?? null;
        const uploadId: number | undefined = scans?.pages.find((p) => p.id === anchor)?.upload_id;
        const upload = scans?.uploads.find((u) => u.id === uploadId);
        return (
            scans !== undefined &&
            anchor !== null &&
            perCopy !== null &&
            upload?.split_method === "page_count" &&
            splitRest(stripFrom(scans), anchor, perCopy) !== null
        );
    }

    function change(label: string, compute: (strip: EditStrip) => StripChange | null): void {
        enqueue(async () => {
            if (!data.value) {
                return;
            }
            const current: EditStrip = stripFrom(data.value);
            const result: StripChange | null = compute(current);
            const before: StripIn = toStripIn(current);
            const after: StripIn | null = result ? toStripIn(result.strip) : null;
            if (after === null || sameStrip(after, before)) {
                return;
            }
            if (await send(after)) {
                history.value.push({ before, label });
                offer.value = worthOffering(result?.anchor ?? null)
                    ? (result?.anchor ?? null)
                    : null;
                showToast(label, true);
            }
        });
    }

    function undo(): void {
        enqueue(async () => {
            const last: Done | undefined = history.value.pop();
            if (last === undefined) {
                return;
            }
            offer.value = null;
            if (await send(last.before)) {
                showToast(t("scans.edit.undone", { what: last.label }), false);
            }
        });
    }

    function splitAgain(): void {
        const anchor: number | null = offer.value;
        const perCopy: number | null = data.value?.pages_per_copy ?? null;
        if (anchor === null || perCopy === null) {
            return;
        }
        change(t("scans.edit.splitAgain"), (strip) => splitRest(strip, anchor, perCopy));
    }

    // Undo can't go back past an upload that came or went: the strip has other pages now.
    watch(
        () => pagesKey(data.value),
        (now, before) => {
            if (before !== "" && now !== before) {
                history.value = [];
                offer.value = null;
            }
        },
    );

    return {
        change,
        undo,
        canUndo: computed<boolean>(() => history.value.length > 0),
        offer,
        splitAgain,
        dismissOffer: () => {
            offer.value = null;
        },
    };
}
