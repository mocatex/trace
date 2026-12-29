/** The final results as a table: a column per exercise, a row per student; and a column of it as
 * text for a spreadsheet. */
import type { Final, FinalCopy } from "@/api/final";

type Student = Final["absent"][number];
type Answer = FinalCopy["answers"][number];

export interface FinalRow {
    student: Student;
    /** undefined: absent. */
    copy: FinalCopy | undefined;
}

export function byName(locale: string): (a: FinalRow, b: FinalRow) => number {
    return ({ student: a }, { student: b }) =>
        a.last_name.localeCompare(b.last_name, locale) ||
        a.first_name.localeCompare(b.first_name, locale) ||
        a.id - b.id;
}

/** Everyone, by name. The absent have a row too: a copied column then has a row for each. */
export function finalRows(final: Final, locale: string): FinalRow[] {
    return [
        ...final.copies.map((copy) => ({ student: copy.student, copy })),
        ...final.absent.map((student) => ({ student, copy: undefined })),
    ].toSorted(byName(locale));
}

/** The exercises' labels, in the exam's order. Variants share the column of the same label. */
export function exerciseLabels(copies: FinalCopy[]): string[] {
    const variants = new Map(copies.map((copy) => [copy.variant ?? "", copy.answers]));
    const inOrder = [...variants].toSorted(([a], [b]) => a.localeCompare(b));
    return [...new Set(inOrder.flatMap(([, answers]) => answers.map((a) => a.label)))];
}

export function answerTo(label: string, copy: FinalCopy | undefined): Answer | undefined {
    return copy?.answers.find((answer) => answer.label === label);
}

export type Column = "points" | "mark";

/** A column for the clipboard, a line per row, as Excel, Numbers and Sheets paste it below each
 * other: without a heading, to go beside a list of names. With a decimal point, as a Swiss Excel
 * reads it; an empty line for the absent. */
export function columnText(rows: FinalRow[], column: Column): string {
    return rows.map(({ copy }) => String(copy?.[column] ?? "")).join("\n");
}
