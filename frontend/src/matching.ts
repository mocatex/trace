/** Rules of the Students step: who the picker offers, and where Enter goes next. */
import type { CopyMatch, ReaderState, StudentMatch } from "@/api/matching";

/** "Müller Anna", as the class list writes names. */
export function studentName(student: Pick<StudentMatch, "last_name" | "first_name">): string {
    return `${student.last_name} ${student.first_name}`;
}

/** One student as the picker offers them (found by studentSearch.ts). */
export interface StudentOption {
    value: number;
    /** "Müller Anna". */
    label: string;
    left: boolean;
    /** The number of another copy that has this student: picking them moves them here. */
    elsewhere: number | null;
}

/** The class for one copy's picker, by name; students who left come last. */
export function studentOptions(
    students: readonly StudentMatch[],
    copies: readonly Pick<CopyMatch, "id" | "number">[],
    forCopy: number,
): StudentOption[] {
    const numbers = new Map<number, number>(copies.map((c) => [c.id, c.number]));
    const options: StudentOption[] = students.map((s) => ({
        value: s.id,
        label: studentName(s),
        left: s.left,
        elsewhere:
            s.copy_id !== null && s.copy_id !== forCopy ? (numbers.get(s.copy_id) ?? null) : null,
    }));
    return [...options.filter((o) => !o.left), ...options.filter((o) => o.left)];
}

/** The copy Enter goes to after `fromId` got its student: the next one in the list without a
 * student, from the top again after the last; null when every copy has one. */
export function nextWithout(
    copies: readonly Pick<CopyMatch, "id" | "student_id">[],
    fromId: number,
): number | null {
    const at: number = copies.findIndex((c) => c.id === fromId);
    const order = [...copies.slice(at + 1), ...copies.slice(0, Math.max(at, 0))];
    return order.find((c) => c.student_id === null && c.id !== fromId)?.id ?? null;
}

/** Students of the class expected to have a copy but without one: those who left aren't. */
export function withoutCopy(students: readonly StudentMatch[]): StudentMatch[] {
    return students.filter((s) => s.copy_id === null && !s.left);
}

/** The name reader is at work: the Students step asks again shortly. */
export function readerBusy(state: ReaderState | undefined): boolean {
    return state === "waiting" || state === "downloading" || state === "reading";
}
