import { api } from "./client";
import { send } from "./errors";

/** Markdown as HTML, by the same renderer as the reports, for the editor's live preview.
 * Formulas come back as `.math` elements for `renderFormulas`. */
export async function renderMarkdown(text: string): Promise<string> {
    const { html } = await send(api.POST("/api/markdown", { body: { text } }));
    return html;
}
