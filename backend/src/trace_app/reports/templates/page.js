(() => {
    "use strict";

    // Formulas, as in the app (MarkdownView.vue); KaTeX is there only if the report has some.
    for (const math of document.querySelectorAll(".math")) {
        katex.render(math.textContent, math, {
            displayMode: !math.classList.contains("inline"),
            throwOnError: false,
        });
    }

    // A link in a task opens beside the report.
    for (const link of document.querySelectorAll(".markdown a")) {
        link.target = "_blank";
        link.rel = "noopener noreferrer";
    }
})();
