import { describe, expect, it } from "vitest";

import type { StudentMatch } from "@/api/matching";

import { nextWithout, studentOptions, withoutCopy } from "./matching";

function student(id: number, last: string, extra: Partial<StudentMatch> = {}): StudentMatch {
    return {
        id,
        last_name: last,
        first_name: "Kim",
        left: false,
        copy_id: null,
        absent: false,
        ...extra,
    };
}

describe("studentOptions", () => {
    const students = [
        student(1, "Arni", { left: true }),
        student(2, "Keller", { copy_id: 20 }),
        student(3, "Müller", { copy_id: 10 }),
    ];
    const copies = [
        { id: 10, number: 1 },
        { id: 20, number: 2 },
    ];

    it("offers students who left last, and says which other copy a student has", () => {
        const options = studentOptions(students, copies, 10);
        expect(options.map((o) => [o.label, o.elsewhere])).toEqual([
            ["Keller Kim", 2],
            ["Müller Kim", null], // this copy's own student
            ["Arni Kim", null],
        ]);
        expect(options[1]?.alias).toBe("Kim Müller");
    });
});

describe("nextWithout", () => {
    const copies = [
        { id: 1, student_id: null },
        { id: 2, student_id: 7 },
        { id: 3, student_id: null },
        { id: 4, student_id: 8 },
    ];

    it("goes on to the next copy without a student, then from the top", () => {
        expect(nextWithout(copies, 1)).toBe(3);
        expect(nextWithout(copies, 3)).toBe(1);
        expect(nextWithout(copies, 4)).toBe(1);
    });

    it("is null when every other copy has its student", () => {
        expect(nextWithout([{ id: 1, student_id: null }], 1)).toBeNull();
    });
});

describe("withoutCopy", () => {
    it("lists students without a copy, not those who left", () => {
        const found = withoutCopy([
            student(1, "A"),
            student(2, "B", { copy_id: 5 }),
            student(3, "C", { left: true }),
        ]);
        expect(found.map((s) => s.id)).toEqual([1]);
    });
});
