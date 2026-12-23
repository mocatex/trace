/**
 * Rubrics (spec §7.2) in the frontend: their types and the small rules the editor needs.
 * Whether a rubric can be confirmed is decided by the backend (`rubric_problems`).
 */
import type { components } from "@/api/schema";

export type Rubric = components["schemas"]["Rubric-Output"];
export type Criterion = components["schemas"]["Criterion-Output"];
export type Level = components["schemas"]["Level-Output"];
export type Mistake = components["schemas"]["Mistake-Output"];
export type RubricProblem = components["schemas"]["Problem"];
export type RubricVersion = components["schemas"]["RubricVersionOut"];

/** Two decimals at most, without the float noise of e.g. 0.1 + 0.2. */
function round(value: number): number {
    return Math.round(value * 100) / 100;
}

/**
 * The ID of a new criterion: k1, k2, …, one after the highest. Never shown; it stays when
 * criteria are reordered, so the AI's point breakdown always refers to the right one.
 */
export function nextCriterionId(criteria: readonly Criterion[]): string {
    const numbers: number[] = criteria
        .map((criterion) => /^k(\d+)$/.exec(criterion.id)?.[1])
        .filter((found): found is string => found !== undefined)
        .map(Number);
    return `k${String(Math.max(0, ...numbers) + 1)}`;
}

/** The sum of the criteria's points. */
export function distributedPoints(criteria: readonly Criterion[]): number {
    return round(criteria.reduce((sum, criterion) => sum + criterion.max_points, 0));
}

/** A new criterion with the points that are still left (at least 0). */
export function newCriterion(criteria: readonly Criterion[], maxPoints: number): Criterion {
    return {
        id: nextCriterionId(criteria),
        description: "",
        max_points: Math.max(0, round(maxPoints - distributedPoints(criteria))),
        levels: [],
    };
}

/** A copy to edit, so changes never reach the loaded data before they're saved. */
export function copyRubric(rubric: Rubric): Rubric {
    return JSON.parse(JSON.stringify(rubric)) as Rubric;
}

/** How `ProblemPlaces.levels` names a level: "1:0" is the first level of the second criterion. */
export function levelPlace(criterion: number, level: number): string {
    return `${String(criterion)}:${String(level)}`;
}

/** Where the problems are, so the editor can mark those fields. */
export interface ProblemPlaces {
    criteria: Set<number>;
    /** See `levelPlace`. */
    levels: Set<string>;
    mistakes: Set<number>;
}

export function problemPlaces(problems: readonly RubricProblem[]): ProblemPlaces {
    const places: ProblemPlaces = { criteria: new Set(), levels: new Set(), mistakes: new Set() };
    for (const problem of problems) {
        const { criterion_index: criterion, level_index: level, mistake_index: mistake } = problem;
        if (criterion !== null && criterion !== undefined) {
            if (level !== null && level !== undefined) {
                places.levels.add(levelPlace(criterion, level));
            } else {
                places.criteria.add(criterion);
            }
        }
        if (mistake !== null && mistake !== undefined) {
            places.mistakes.add(mistake);
        }
    }
    return places;
}

/** A problem as an i18n key under `rubric.problems` and the values for its text. */
export interface ProblemMessage {
    key: string;
    params: Record<string, string | number>;
}

export function problemMessage(
    problem: RubricProblem,
    exercise: { max_points: number; point_step: number },
    points: (value: number) => string,
): ProblemMessage {
    const index: number | null | undefined = problem.mistake_index ?? problem.criterion_index;
    return {
        key: `rubric.problems.${problem.code}`,
        params: {
            number: (index ?? 0) + 1,
            points: points(problem.points ?? 0),
            max: points(exercise.max_points),
            step: points(exercise.point_step),
        },
    };
}

/** Newest first, as the version list shows them. */
export function newestFirst(versions: readonly RubricVersion[]): RubricVersion[] {
    return versions.toSorted((a, b) => b.version - a.version);
}
