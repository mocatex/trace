import { describe, expect, it } from "vitest";

import { fold, searchStudents, typosToStart, wordFit, words } from "./studentSearch";

const CLASS = [
    "Ärni Zoë",
    "Baumann Lina",
    "Keller Ben",
    "Maier Max",
    "Meier Mia",
    "Müller Anna",
    "Müller Max",
    "Strauss Samuel",
    "Weber Luca",
    "Brunner Sara", // left the class: offered last
].map((label) => ({ label }));

function found(typed: string): string[] {
    return searchStudents(CLASS, typed).map((o) => o.label);
}

describe("fold", () => {
    it("ignores case, accents and the German spellings", () => {
        expect(fold("Müller")).toBe("muller");
        expect(fold("MUELLER")).toBe("muller");
        expect(fold("Zoë Ärni")).toBe("zo arni");
        expect(fold("Aerni")).toBe("arni");
        expect(fold("Strauß")).toBe("strauss");
    });

    it("splits words at anything but letters and digits", () => {
        expect(words("Müller, Anna-Lena")).toEqual(["muller", "anna", "lena"]);
        expect(words("  ")).toEqual([]);
    });
});

describe("typosToStart", () => {
    it("counts a wrong, missing, extra or swapped letter as one", () => {
        expect(typosToStart("kelelr", "keller", 1)).toBe(1); // swapped
        expect(typosToStart("muler", "muller", 1)).toBe(1); // missing
        expect(typosToStart("kellerr", "keller", 1)).toBe(1); // extra
        expect(typosToStart("baumen", "baumann", 1)).toBe(1); // wrong, then the start
        expect(typosToStart("strasus", "strauss", 2)).toBe(1);
    });

    it("gives up beyond the limit", () => {
        expect(typosToStart("kalelr", "keller", 1)).toBeNull();
        expect(typosToStart("xyzw", "keller", 1)).toBeNull();
    });
});

describe("wordFit", () => {
    it("ranks the whole word, its start, inside it, then typos", () => {
        expect(wordFit("keller", "keller")).toBe(0);
        expect(wordFit("kel", "keller")).toBe(1);
        expect(wordFit("ller", "keller")).toBe(2);
        expect(wordFit("kelelr", "keller")).toBe(3);
        expect(wordFit("kelelrr", "keller")).toBe(4);
    });

    it("forgives no typo in a word of up to 3 letters", () => {
        expect(wordFit("kal", "keller")).toBeNull();
        expect(wordFit("l", "keller")).toBeNull(); // one letter: only a word's start
        expect(wordFit("ell", "keller")).toBeNull(); // inside a word: 4 letters or more
    });
});

describe("searchStudents", () => {
    it("finds a name by the starts of its words, in any order", () => {
        expect(found("mül")).toEqual(["Müller Anna", "Müller Max"]);
        expect(found("an mü")).toEqual(["Müller Anna"]);
        expect(found("mü an")).toEqual(["Müller Anna"]);
        expect(found("Müller, Anna")).toEqual(["Müller Anna"]);
        expect(found("Anna Müller")).toEqual(["Müller Anna"]);
    });

    it("needs a different word of the name for each typed word", () => {
        expect(found("muller m")).toEqual(["Müller Max"]);
    });

    it("ignores case, accents and ae/oe/ue/ss", () => {
        expect(found("MUELLER ANNA")).toEqual(["Müller Anna"]);
        expect(found("zoe aerni")).toEqual(["Ärni Zoë"]);
        expect(found("strauß")).toEqual(["Strauss Samuel"]);
    });

    it("forgives typos, but puts them after the real fits", () => {
        expect(found("mulelr")).toEqual(["Müller Anna", "Müller Max"]);
        expect(found("Kelelr")).toEqual(["Keller Ben"]);
        expect(found("muler anna")).toEqual(["Müller Anna"]);
        // "Meier" itself first, "Maier" (one letter off) after it.
        expect(found("meier")).toEqual(["Meier Mia", "Maier Max"]);
    });

    it("keeps the list's order among equal fits (those who left last)", () => {
        expect(found("ma")).toEqual(["Maier Max", "Müller Max"]); // not inside Baumann
        // Inside a word from 4 letters on; then "Anna", one letter off.
        expect(found("mann")).toEqual(["Baumann Lina", "Müller Anna"]);
        expect(found("sa")).toEqual(["Strauss Samuel", "Brunner Sara"]);
    });

    it("shows everyone, unchanged, while nothing is typed", () => {
        expect(searchStudents(CLASS, "")).toBe(CLASS);
        expect(searchStudents(CLASS, " , ")).toBe(CLASS);
        expect(found("xq")).toEqual([]);
    });

    it("stays fast: a keystroke in a big class takes well under a millisecond", () => {
        const big = Array.from({ length: 40 }, (_, i) => ({
            label: `Nachname${String(i)} Vorname${String(i)}`,
        }));
        const typed = ["n", "na", "nac", "nach", "nachn", "nachnme", "nachnme1", "nachnme1 vor"];
        searchStudents(big, "warm up");
        const start: number = performance.now();
        for (let round = 0; round < 100; round++) {
            for (const text of typed) {
                searchStudents(big, text);
            }
        }
        const perKeystroke: number = (performance.now() - start) / (100 * typed.length);
        expect(perKeystroke).toBeLessThan(1);
    });
});
