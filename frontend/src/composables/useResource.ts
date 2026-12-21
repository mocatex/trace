import { ref, shallowRef, type Ref, type ShallowRef } from "vue";

export interface Resource<T> {
    /** The loaded data; `undefined` until the first load has finished. */
    data: ShallowRef<T | undefined>;
    /** The error of the last load, or `null`. */
    error: Ref<unknown>;
    loading: Ref<boolean>;
    /** Load again, e.g. after a change. */
    reload: () => Promise<void>;
}

/**
 * Data from the backend for a page: loaded right away, loaded again with `reload()`.
 * The server is the source of truth, so after every change the page simply reloads.
 */
export function useResource<T>(load: () => Promise<T>): Resource<T> {
    const data = shallowRef<T>();
    const error = ref<unknown>(null);
    const loading = ref(false);
    let latest = 0; // only the newest load may set the data, if several overlap

    async function reload(): Promise<void> {
        const current = ++latest;
        loading.value = true;
        try {
            const result = await load();
            if (current === latest) {
                data.value = result;
                error.value = null;
            }
        } catch (caught: unknown) {
            if (current === latest) {
                error.value = caught;
            }
        } finally {
            if (current === latest) {
                loading.value = false;
            }
        }
    }

    void reload();
    return { data, error, loading, reload };
}
