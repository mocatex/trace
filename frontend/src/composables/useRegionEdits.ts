import { useToast } from "@nuxt/ui/composables";
import { computed, ref, type Ref } from "vue";
import { useI18n } from "vue-i18n";

import { ApiError } from "@/api/errors";
import { saveCopyRegions, saveTemplate, type Regions } from "@/api/regions";
import { COUNTDOWN, UNDO_MS } from "@/composables/useUndo";
import { errorMessage } from "@/i18n";
import { restorable, sameRegions, toInput, type EditRegion } from "@/regions";

/** Whose regions a change is about: a form's template (every copy), or one copy's own. */
export type Scope = { kind: "form"; id: number } | { kind: "copy"; id: number };

function sameScope(a: Scope, b: Scope): boolean {
    return a.kind === b.kind && a.id === b.id;
}

/** A change that can be undone: the regions from before, and what the toast said. */
interface Done {
    scope: Scope;
    before: EditRegion[];
    label: string;
}

export interface RegionEdits {
    /** A form's template, or a copy's own regions, as shown: a change shows at once, before
     * it's saved. */
    shown: (scope: Scope) => EditRegion[];
    /**
     * Change a form's template or a copy's own regions. `compute` gets them as stored when the
     * change's turn comes
     * (changes are sent one after another), and gives the new list, or null for no change.
     * `label` is the toast's text, with an Undo button for 10 seconds; `note` makes it a short
     * note without one (moving and resizing: Cmd+Z still undoes it). Resolves, once saved,
     * with the ids of the regions it added.
     */
    change: (
        label: string,
        scope: Scope,
        compute: (regions: EditRegion[]) => EditRegion[] | null,
        options?: { note?: boolean },
    ) => Promise<number[]>;
    /** Undo the last change (the toast's Undo, or Cmd+Z); back through all changes made
     * since the Regions step was opened. */
    undo: () => void;
    canUndo: Readonly<Ref<boolean>>;
}

export function useRegionEdits(
    data: Ref<Regions | undefined>,
    reload: () => Promise<void>,
): RegionEdits {
    const { t } = useI18n();
    const toast = useToast();
    const history = ref<Done[]>([]);
    /** The last change, shown until it's saved. */
    const preview = ref<{ scope: Scope; regions: EditRegion[]; serial: number } | null>(null);
    let serial = 0;
    /** Changes and undos run one after another, each on the regions the one before left. */
    let queue: Promise<void> = Promise.resolve();
    /** One toast at a time: a new change replaces the last one's. */
    let lastToast: string | number | undefined;

    function stored(scope: Scope): EditRegion[] {
        return (data.value?.regions ?? [])
            .filter((r) =>
                scope.kind === "form"
                    ? r.form_id === scope.id && r.submission_id === null
                    : r.submission_id === scope.id,
            )
            .map(toInput);
    }

    function shown(scope: Scope): EditRegion[] {
        return preview.value && sameScope(preview.value.scope, scope)
            ? preview.value.regions
            : stored(scope);
    }

    /** "undoable": with an Undo button for 10 seconds; "note": a short note (the change is
     * saved, Cmd+Z undoes it); "undone": after Undo. */
    function showToast(title: string, kind: "undoable" | "note" | "undone"): void {
        if (lastToast !== undefined) {
            toast.remove(lastToast);
        }
        const undoable: boolean = kind === "undoable";
        lastToast = toast.add({
            title,
            icon: kind === "undone" ? "i-lucide-undo-2" : "i-lucide-check",
            duration: undoable ? UNDO_MS : kind === "note" ? 2500 : 4000,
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

    /** Sends the regions; on failure reloads, and returns false. */
    async function send(scope: Scope, regions: EditRegion[]): Promise<boolean> {
        try {
            data.value =
                scope.kind === "form"
                    ? await saveTemplate(scope.id, regions)
                    : await saveCopyRegions(scope.id, regions);
            return true;
        } catch (error: unknown) {
            const outdated: boolean = error instanceof ApiError && error.code === "regions_changed";
            toast.add({
                title: outdated ? t("regions.changedMeanwhile") : errorMessage(error),
                color: outdated ? "warning" : "error",
                icon: "i-lucide-circle-alert",
            });
            if (outdated) {
                history.value = [];
            }
            await reload();
            return false;
        }
    }

    function change(
        label: string,
        scope: Scope,
        compute: (regions: EditRegion[]) => EditRegion[] | null,
        options: { note?: boolean } = {},
    ): Promise<number[]> {
        const now: EditRegion[] = shown(scope);
        const next: EditRegion[] | null = compute(now);
        if (next === null || sameRegions(next, now)) {
            return Promise.resolve([]);
        }
        serial += 1;
        const mine: number = serial;
        preview.value = { scope, regions: next, serial: mine };
        return new Promise<number[]>((resolve) => {
            queue = queue.then(async () => {
                const before: EditRegion[] = stored(scope);
                const after: EditRegion[] | null = compute(before);
                let added: number[] = [];
                if (after !== null && !sameRegions(after, before)) {
                    const known = new Set<number | null>(before.map((r) => r.id));
                    if (await send(scope, after)) {
                        history.value.push({ scope, before, label });
                        showToast(label, options.note ? "note" : "undoable");
                        added = stored(scope)
                            .map((r) => r.id)
                            .filter((id): id is number => id !== null && !known.has(id));
                    }
                }
                if (preview.value?.serial === mine) {
                    preview.value = null; // a later change keeps its own preview
                }
                resolve(added);
            });
        });
    }

    function undo(): void {
        queue = queue.then(async () => {
            const last: Done | undefined = history.value.pop();
            if (last === undefined) {
                return;
            }
            const ids = new Set<number>((data.value?.regions ?? []).map((region) => region.id));
            if (await send(last.scope, restorable(last.before, ids))) {
                showToast(t("regions.undone", { what: last.label }), "undone");
            }
        });
    }

    return {
        shown,
        change,
        undo,
        canUndo: computed<boolean>(() => history.value.length > 0),
    };
}
