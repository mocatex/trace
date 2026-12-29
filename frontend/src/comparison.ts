/** Comparing an exercise's answers on its AI observations (spec §4.6): which rows differ, and
 * what full points would change. */
import type { AnswerResult, ExerciseAnswers } from "@/api/grading";
import type { ComparedAnswer, Comparison } from "@/api/review";

/** An answer with its points per criterion. */
export interface ComparedResult {
    answer: AnswerResult;
    compared: ComparedAnswer;
}

/** The exercise's answers that can be compared, by copy number: blank ones have nothing to. */
export function comparedResults(
    exercise: ExerciseAnswers,
    comparison: Comparison,
): ComparedResult[] {
    const compared = new Map(comparison.answers.map((a) => [a.sheet_id, a]));
    return exercise.answers.flatMap((answer) => {
        const found: ComparedAnswer | undefined = compared.get(answer.sheet_id);
        return found && !isBlank(answer) ? [{ answer, compared: found }] : [];
    });
}

export function isBlank(answer: AnswerResult): boolean {
    return answer.state === "blank" && !answer.own;
}

export function pointsOn(compared: ComparedAnswer, criterionId: string): number | undefined {
    return compared.breakdown.find((c) => c.criterion_id === criterionId)?.points;
}

/** The answers got different points on the criterion. */
export function differs(results: readonly ComparedResult[], criterionId: string): boolean {
    const points = results
        .map((r) => pointsOn(r.compared, criterionId))
        .filter((p) => p !== undefined);
    return new Set(points).size > 1;
}

/** How many of these answers get more points with full points on the criteria. Without points
 * yet (graded by hand), only full points on the whole exercise give any (as in the backend,
 * services/full_points.py). */
export function gaining(
    answers: readonly ComparedAnswer[],
    comparison: Comparison,
    criteria: readonly string[],
): number {
    const chosen = comparison.criteria.filter((c) => criteria.includes(c.id));
    const whole: boolean = chosen.length === comparison.criteria.length;
    return answers.filter((answer) =>
        answer.breakdown.length === 0
            ? whole
            : chosen.some((c) => (pointsOn(answer, c.id) ?? 0) < c.max_points),
    ).length;
}
