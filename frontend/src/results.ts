/**
 * Grading results on the Grading step: in which order an exercise's answers are shown, and how
 * each kind of result looks.
 */
import type { BadgeProps } from "@nuxt/ui";
import { useLocalStorage } from "@vueuse/core";

import type { AnswerResult, AnswerState } from "@/api/grading";

/** Whether the results show whose answer it is; hidden at first, so the AI's grades are judged
 * without thinking of the student. Remembered in this browser. */
export const showNames = useLocalStorage<boolean>("trace-show-names", false);

/** What needs a look first: answers to grade by hand, then flagged ones and those a consistency
 * warning names, then the rest by copy, those not graded yet last. */
export function resultOrder(answers: readonly AnswerResult[]): AnswerResult[] {
    return answers.toSorted((a, b) => rank(a) - rank(b) || a.copy_number - b.copy_number);
}

function rank(answer: AnswerResult): number {
    if (answer.own) {
        return 2;
    }
    if (answer.state === "failed") {
        return 0;
    }
    if (answer.state === "graded" && (answer.flags.length > 0 || answer.warnings.length > 0)) {
        return 1;
    }
    return answer.state === "open" ? 3 : 2;
}

export interface ResultLook {
    color: NonNullable<BadgeProps["color"]>;
    icon: string;
}

export function resultLook(answer: Pick<AnswerResult, "state" | "flags" | "own">): ResultLook {
    if (answer.own) {
        return { color: "primary", icon: "i-lucide-pen-line" };
    }
    const looks: Record<AnswerState, ResultLook> = {
        graded: { color: "primary", icon: "i-lucide-sparkles" },
        blank: { color: "neutral", icon: "i-lucide-circle-slash" },
        failed: { color: "error", icon: "i-lucide-hand" },
        stale: { color: "neutral", icon: "i-lucide-history" },
        open: { color: "neutral", icon: "i-lucide-hourglass" },
    };
    return answer.state === "graded" && answer.flags.length > 0
        ? { color: "warning", icon: "i-lucide-flag" }
        : looks[answer.state];
}

/** The kinds of a cohort observation, in the order the AI's prompt names them. */
export const OBSERVATION_TYPES = [
    "common_mistake",
    "ambiguous_question",
    "rubric_gap",
    "consistency",
] as const;

/** "Keller Ben" when names are shown, else the pseudonym ("K7M2-Q9XD"). */
export function whose(answer: AnswerResult, names: boolean): string {
    return names && answer.student
        ? `${answer.student.last_name} ${answer.student.first_name}`
        : answer.pseudonym;
}

/** What the cohort pass found, by its type. */
export const OBSERVATION_ICONS: Record<string, string> = {
    common_mistake: "i-lucide-repeat",
    ambiguous_question: "i-lucide-circle-help",
    rubric_gap: "i-lucide-list-x",
    consistency: "i-lucide-scale",
};
