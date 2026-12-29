/** The final results as a table: a column per exercise, a row per student, and as text that a
 * spreadsheet splits into cells. */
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

export type CopyWhat = "all" | "namesAndMarks" | "marks";

export interface ColumnNames {
    lastName: string;
    firstName: string;
    variant: string;
    exercise: (label: string) => string;
    total: string;
    mark: string;
}

/** For the clipboard: cells divided by tabs, as Excel, Numbers and Sheets paste them. Only the
 * marks: without a heading, to paste beside a list of names. */
export function spreadsheetText(what: CopyWhat, rows: FinalRow[], names: ColumnNames): string {
    const copies: FinalCopy[] = rows.flatMap((row) => row.copy ?? []);
    const mark = (row: FinalRow): string => number(row.copy?.mark);
    if (what === "marks") {
        return rows.map(mark).join("\n");
    }
    const all: boolean = what === "all";
    const labels: string[] = all ? exerciseLabels(copies) : [];
    const variants: boolean = all && copies.some((copy) => copy.variant !== null);
    const heading: string[] = [
        names.lastName,
        names.firstName,
        ...(variants ? [names.variant] : []),
        ...labels.map((label) => names.exercise(label)),
        ...(all ? [names.total] : []),
        names.mark,
    ];
    const cells: string[][] = rows.map((row) => [
        row.student.last_name,
        row.student.first_name,
        ...(variants ? [row.copy?.variant ?? ""] : []),
        ...labels.map((label) => number(answerTo(label, row.copy)?.points)),
        ...(all ? [number(row.copy?.points)] : []),
        mark(row),
    ]);
    return [heading, ...cells].map((line) => line.map(cell).join("\t")).join("\n");
}

/** With a point, as a Swiss Excel reads it; empty if there is none. */
function number(value: number | null | undefined): string {
    return value === null || value === undefined ? "" : String(value);
}

/** One cell stays one cell, and is never read as a formula. */
function cell(text: string): string {
    const plain: string = text.replaceAll(/\s+/g, " ").trim();
    return /^[=+@-]/.test(plain) ? `'${plain}` : plain;
}
