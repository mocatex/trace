/**
 * What the Evaluation step's charts and lists show, worked out from the compared answers
 * (M9 step 3): the dots of the scatter chart, the bars of the spread of differences, and the
 * answers where the AI is furthest from the teacher.
 */
import type { ComparedAnswer, StudentMarks } from "@/api/evaluation";

/** One dot: every answer with these points from both. */
export interface ScatterPoint {
    teacher: number;
    ai: number;
    count: number;
}

/** Answers with the same points from both are one dot, sized by how many they are. */
export function scatterPoints(answers: readonly ComparedAnswer[]): ScatterPoint[] {
    const byPair = new Map<string, ScatterPoint>();
    for (const answer of answers) {
        const key = `${String(answer.teacher_points)}:${String(answer.ai_points)}`;
        const found: ScatterPoint | undefined = byPair.get(key);
        if (found) {
            found.count += 1;
        } else {
            byPair.set(key, { teacher: answer.teacher_points, ai: answer.ai_points, count: 1 });
        }
    }
    return [...byPair.values()];
}

/** One bar: how many answers the AI was `difference` points off (AI minus teacher). */
export interface DifferenceBin {
    difference: number;
    count: number;
}

/** The smallest point step of the answers: the width of a bar (0.5 without answers). */
export function binWidth(answers: readonly ComparedAnswer[]): number {
    return answers.reduce((smallest, a) => Math.min(smallest, a.point_step), 0.5);
}

/** A bar for every difference from the lowest to the highest (at least −1 to +1 bar width),
 * empty ones too, so the bars line up on a scale with 0 in the middle. */
export function differenceBins(answers: readonly ComparedAnswer[]): DifferenceBin[] {
    const width: number = binWidth(answers);
    const counts = new Map<number, number>();
    for (const answer of answers) {
        const bin: number = Math.round(answer.difference / width);
        counts.set(bin, (counts.get(bin) ?? 0) + 1);
    }
    const reach: number = Math.max(1, ...[...counts.keys()].map((bin) => Math.abs(bin)));
    const bins: DifferenceBin[] = [];
    for (let bin = -reach; bin <= reach; bin += 1) {
        bins.push({ difference: bin * width, count: counts.get(bin) ?? 0 });
    }
    return bins;
}

/** The answers where the AI and the teacher differ, furthest apart first; ties by copy. */
export function disagreements(answers: readonly ComparedAnswer[]): ComparedAnswer[] {
    return answers
        .filter((a) => a.difference !== 0)
        .toSorted(
            (a, b) =>
                Math.abs(b.difference) - Math.abs(a.difference) ||
                a.answer.copy_number - b.answer.copy_number,
        );
}

/** Students by how far the AI's mark is from the teacher's, furthest first; ties by name. */
export function byMarkGap(
    marks: readonly StudentMarks[],
    name: (studentId: number) => string,
): StudentMarks[] {
    return marks.toSorted(
        (a, b) =>
            Math.abs(b.mark_difference) - Math.abs(a.mark_difference) ||
            name(a.student_id).localeCompare(name(b.student_id)),
    );
}

/** Where a mark sits on the 1–6 scale, as a share of the track's width. */
export function markPosition(mark: number): number {
    return (Math.min(Math.max(mark, 1), 6) - 1) / 5;
}
