/** Whom an action about an observation is for (ActionScope.vue): only the ticked answers can be
 * chosen while some are ticked; without any, it's for everyone. */
import { computed, ref, type WritableComputedRef } from "vue";

export type Scope = "everyone" | "picked";

export function useActionScope(props: {
    /** Sheets ticked in the comparison. */
    readonly picked: readonly number[];
    /** Whom it's for at first. */
    readonly scope: Scope;
}): WritableComputedRef<Scope> {
    const chosen = ref<Scope>(props.picked.length > 0 ? props.scope : "everyone");
    return computed<Scope>({
        get: () => (props.picked.length > 0 ? chosen.value : "everyone"),
        set: (value) => {
            chosen.value = value;
        },
    });
}
