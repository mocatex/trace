/** Placing figures in Markdown: `![](figure:<name>)` on a line of its own. */

/** The first picture among pasted or dropped files, or undefined (then it's a normal paste). */
export function pictureIn(files: FileList | null | undefined): File | undefined {
    return Array.from(files ?? []).find((file) => file.type.startsWith("image/"));
}

/** `text` with the figure placed at `position`, on a line of its own with blank lines
 * around it, and where the cursor goes after it. */
export function placeFigure(
    text: string,
    position: number,
    name: string,
): { text: string; cursor: number } {
    const before: string = text.slice(0, position);
    const after: string = text.slice(position);
    const lead: string =
        before === "" || before.endsWith("\n\n") ? "" : before.endsWith("\n") ? "\n" : "\n\n";
    const trail: string =
        after === "" || after.startsWith("\n\n") ? "" : after.startsWith("\n") ? "\n" : "\n\n";
    const snippet: string = `${lead}![](figure:${name})${trail}`;
    return { text: before + snippet + after, cursor: before.length + snippet.length };
}

/** The text with every `figure:old` (any case) changed to `figure:new`: the same rule as the
 * backend's, for a text being edited while its figure is renamed. */
export function renameReferences(text: string, old: string, name: string): string {
    const escaped: string = old.replace(/[.*+?^${}()|[\]\\]/g, String.raw`\$&`);
    return text.replace(
        new RegExp(String.raw`(?<=[(<\s])figure:${escaped}(?=[\s)>])`, "gi"),
        `figure:${name}`,
    );
}
