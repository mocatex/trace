import { api } from "./client";
import { send } from "./errors";

/** Markdown as HTML, by the same renderer as the reports, for the editor's live preview.
 * Formulas come back as `.math` elements, which MarkdownView draws; `figure:<name>` shows
 * the figures of `exerciseId`. */
export async function renderMarkdown(text: string, exerciseId?: number): Promise<string> {
    const { html } = await send(
        api.POST("/api/markdown", { body: { text, exercise_id: exerciseId ?? null } }),
    );
    return html;
}
