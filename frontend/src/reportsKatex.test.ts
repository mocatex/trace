// @vitest-environment node
import { readFile } from "node:fs/promises";

import { expect, it } from "vitest";

/** Reports bring their own copy of KaTeX along, as the backend makes them. After an update of
 * KaTeX here, copy its files to backend/src/trace_app/reports/katex too. */
it("the reports draw formulas with the app's KaTeX", async () => {
    const files = ["katex.min.js", "katex.min.css"];
    for (const file of files) {
        const [app, reports] = await Promise.all([
            readFile(`node_modules/katex/dist/${file}`, "utf-8"),
            readFile(`../backend/src/trace_app/reports/katex/${file}`, "utf-8"),
        ]);
        expect(reports.trimEnd() === app.trimEnd(), file).toBe(true);
    }
});
