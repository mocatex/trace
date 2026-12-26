import { ref, watch, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import { arrangeStrip, type Scans, type StripIn } from "@/api/scans";
import { useEditQueue } from "@/composables/useEditQueue";
import { useGradeLoss } from "@/composables/useGradeLoss";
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
    const { enqueue, history, canUndo, notify, failed } = useEditQueue<Done>(() => {
        undo();
    });
    const offer = ref<number | null>(null);
    const gradeLoss = useGradeLoss();

    /** A copy's number in the strip ("Copy 3"), from its id. */
    function copyNumber(copyId: number): number | undefined {
        const index: number = data.value?.copies.findIndex((copy) => copy.id === copyId) ?? -1;
        return index >= 0 ? index + 1 : undefined;
    }

    /** Sends the strip; if it changes graded copies, asks first. Returns false when nothing
     * changed: the teacher kept the grades, or it failed (then the strip is reloaded). */
    async function send(strip: StripIn): Promise<boolean> {
        try {
            const sent: Scans | undefined = await gradeLoss.send(
                (deleteGrades) => arrangeStrip(examId(), { ...strip, delete_grades: deleteGrades }),
                copyNumber,
            );
            if (sent === undefined) {
                return false;
            }
            data.value = sent;
            return true;
        } catch (error: unknown) {
            failed(error, { code: "strip_changed", title: t("scans.edit.changedMeanwhile") });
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
                notify(label, "undoable");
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
                notify(t("scans.edit.undone", { what: last.label }), "undone");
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
        canUndo,
        offer,
        splitAgain,
        dismissOffer: () => {
            offer.value = null;
        },
    };
}
