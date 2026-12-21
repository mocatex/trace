import { computed, ref, type ComputedRef, type Ref } from "vue";

import { useResource, type Resource } from "@/composables/useResource";

export type ListTab = "active" | "archived";

export interface ArchivableList<T> {
    /** Which items the page shows. */
    tab: Ref<ListTab>;
    active: Resource<T[]>;
    archived: Resource<T[]>;
    /** The items of the chosen tab (empty while loading). */
    rows: ComputedRef<T[]>;
    loading: ComputedRef<boolean>;
    error: ComputedRef<unknown>;
    /** Load both again, e.g. after archiving moved items from one to the other. */
    reload: () => Promise<void>;
}

/**
 * A list with an Active and an Archived tab (classes, modules, courses). Both are loaded
 * at once, so the switch shows both counts and changes tabs without waiting.
 */
export function useArchivableList<T>(load: (archived: boolean) => Promise<T[]>): ArchivableList<T> {
    const tab = ref<ListTab>("active");
    const active = useResource(() => load(false));
    const archived = useResource(() => load(true));
    const shown = computed<Resource<T[]>>(() => (tab.value === "archived" ? archived : active));

    return {
        tab,
        active,
        archived,
        rows: computed(() => shown.value.data.value ?? []),
        loading: computed(() => shown.value.loading.value),
        error: computed(() => shown.value.error.value),
        reload: async () => {
            await Promise.all([active.reload(), archived.reload()]);
        },
    };
}
