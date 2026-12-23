/**
 * What a page, row or link is about, each with its own icon and color, so you see at a
 * glance where you are.
 *
 * Color rules:
 * - Emerald (`primary`) is TRACE's own color: logo, buttons, selection, the page glow.
 * - A kind's color marks *things*: the active sidebar entry, the icon tile of a page header,
 *   of a table row and of a link card. A thing has the same color wherever it appears.
 * - Mentions and headings get the kind's icon in plain grey (`KindRef`), so a page shows
 *   few colors at once.
 */
export interface KindStyle {
    icon: string;
    /** Icon color, readable in light and dark mode. */
    text: string;
    /** Background of the icon tile. */
    tile: string;
    /** The active sidebar entry: soft background, icon and label in the kind's color. */
    nav: string;
}

export const KINDS = {
    class: {
        icon: "i-lucide-users",
        text: "text-sky-600 dark:text-sky-400",
        tile: "bg-sky-500/15",
        nav: "bg-sky-500/10 text-sky-700 dark:text-sky-300",
    },
    module: {
        icon: "i-lucide-book-open",
        text: "text-violet-600 dark:text-violet-400",
        tile: "bg-violet-500/15",
        nav: "bg-violet-500/10 text-violet-700 dark:text-violet-300",
    },
    course: {
        icon: "i-lucide-library",
        text: "text-amber-600 dark:text-amber-400",
        tile: "bg-amber-500/15",
        nav: "bg-amber-500/10 text-amber-700 dark:text-amber-300",
    },
    exam: {
        icon: "i-lucide-file-text",
        text: "text-rose-600 dark:text-rose-400",
        tile: "bg-rose-500/15",
        nav: "bg-rose-500/10 text-rose-700 dark:text-rose-300",
    },
    /** Part of an exam, so in the exam's color. */
    exercise: {
        icon: "i-lucide-list-checks",
        text: "text-rose-600 dark:text-rose-400",
        tile: "bg-rose-500/15",
        nav: "bg-rose-500/10 text-rose-700 dark:text-rose-300",
    },
    settings: {
        icon: "i-lucide-settings",
        text: "text-muted",
        tile: "bg-elevated",
        nav: "bg-neutral-500/10 text-highlighted",
    },
    trash: {
        icon: "i-lucide-trash-2",
        text: "text-muted",
        tile: "bg-elevated",
        nav: "bg-neutral-500/10 text-highlighted",
    },
} as const satisfies Record<string, KindStyle>;

export type Kind = keyof typeof KINDS;
