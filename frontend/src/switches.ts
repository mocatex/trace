/** The look of a small switch made of tabs (UTabs, variant "pill", color "neutral"): as wide
 * as its labels, the chosen one raised. Used for page sizes and the Regions step's views. */
export const SWITCH_UI = {
    root: "w-fit",
    list: "w-fit",
    indicator: "bg-default shadow-xs dark:bg-accented",
    trigger: "grow-0 px-3 data-[state=active]:text-highlighted",
} as const;
