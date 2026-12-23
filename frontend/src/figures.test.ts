import { describe, expect, it } from "vitest";

import { pictureIn, placeFigure, renameReferences } from "@/figures";

describe("placeFigure", () => {
    it("puts the figure on a line of its own", () => {
        expect(placeFigure("Sieh dir das an.", 16, "erd")).toEqual({
            text: "Sieh dir das an.\n\n![](figure:erd)",
            cursor: 33,
        });
        expect(placeFigure("Oben\n\nUnten", 6, "erd").text).toBe(
            "Oben\n\n![](figure:erd)\n\nUnten",
        );
        expect(placeFigure("Oben\nUnten", 5, "erd").text).toBe("Oben\n\n![](figure:erd)\n\nUnten");
        expect(placeFigure("", 0, "fig-1")).toEqual({ text: "![](figure:fig-1)", cursor: 17 });
    });

    it("splits a line in the middle", () => {
        expect(placeFigure("abcdef", 3, "x").text).toBe("abc\n\n![](figure:x)\n\ndef");
    });
});

describe("pictureIn", () => {
    it("finds the first picture and ignores other files", () => {
        const text = new File(["a"], "a.txt", { type: "text/plain" });
        const png = new File(["b"], "b.png", { type: "image/png" });
        const files = { 0: text, 1: png, length: 2, item: (i: number) => [text, png][i] ?? null };
        expect(pictureIn(files as unknown as FileList)).toBe(png);
        expect(pictureIn(null)).toBeUndefined();
    });
});

describe("renameReferences", () => {
    it("changes every reference and nothing else, like the backend", () => {
        const text =
            '![a](figure:ERD) und ![b](figure:erd2)\n![c](figure:erd "Titel") <figure:erd> figure:erd ![d](figure:erd-alt)';
        expect(renameReferences(text, "erd", "er")).toBe(
            '![a](figure:er) und ![b](figure:erd2)\n![c](figure:er "Titel") <figure:er> figure:er ![d](figure:erd-alt)',
        );
        expect(renameReferences("![](figure:a.b) ![](figure:axb)", "a.b", "c")).toBe(
            "![](figure:c) ![](figure:axb)",
        );
    });
});
