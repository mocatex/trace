import { ref, type Ref } from "vue";

import { fetchUpdates, type Updates } from "@/api/updates";

/** One for the whole app: "Check now" in Settings shows in the sidebar at once. */
const updates = ref<Updates>();

/** TRACE's version and newer ones; undefined until loaded. */
export function useUpdates(): { updates: Ref<Updates | undefined>; load: () => Promise<void> } {
    async function load(): Promise<void> {
        try {
            updates.value = await fetchUpdates();
        } catch {
            // Not reachable: the sidebar says so already; what's known stays.
        }
    }
    return { updates, load };
}
