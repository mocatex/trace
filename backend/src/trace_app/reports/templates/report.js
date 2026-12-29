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

    // Contesting exercises: every checkbox and reason of an exercise shows the same choice, and
    // the panel makes the veto file from it (spec §8.1; TRACE reads it in domain/veto_file.py).
    const byId = (id) => document.getElementById(id);
    const all = (selector) => document.querySelectorAll(selector);
    const form = JSON.parse(byId("contest-form").textContent);
    const choices = new Map(
        form.exercises.map((exercise) => [
            exercise.id,
            { ...exercise, chosen: false, reason: "", invalid: false },
        ]),
    );
    const chosen = () => [...choices.values()].filter((choice) => choice.chosen);
    let handedOver = true; // a file or text holds the current choice

    const letters = (text) => (text.match(/[\p{L}\p{N}]/gu) ?? []).length;

    function show() {
        for (const box of all("[data-contest]")) {
            box.checked = choices.get(box.dataset.contest).chosen;
        }
        for (const part of all("[data-reason-of]")) {
            part.hidden = !choices.get(part.dataset.reasonOf).chosen;
        }
        for (const field of all("[data-reason]")) {
            const choice = choices.get(field.dataset.reason);
            if (field.value !== choice.reason) {
                field.value = choice.reason;
            }
            field.setAttribute("aria-invalid", String(choice.invalid));
        }
        for (const error of all("[data-error]")) {
            error.hidden = !choices.get(error.dataset.error).invalid;
        }
        const n = chosen().length;
        byId("contest-count").textContent =
            n === 1 ? form.texts.chosen_one : form.texts.chosen.replace("{n}", n);
        byId("contest-bar").hidden = n === 0;
        document.body.classList.toggle("contesting", n > 0);
    }

    /** After every change: an earlier file or text doesn't hold it. */
    function changed() {
        handedOver = false;
        byId("contest-none").hidden = true;
        byId("contest-done").hidden = true;
        byId("contest-text").hidden = true;
        show();
    }

    /** The file's content, or undefined while something is missing (then it's shown). */
    function content() {
        const items = chosen();
        for (const item of items) {
            item.invalid = letters(item.reason) < form.min_letters;
        }
        byId("contest-none").hidden = items.length > 0;
        show();
        const missing = items.find((item) => item.invalid);
        if (missing) {
            byId("contest-dialog").querySelector(`[data-reason="${missing.id}"]`).focus();
        }
        if (missing || items.length === 0) {
            return undefined;
        }
        const file = {
            format: form.format,
            version: form.version,
            exam_code: form.exam_code,
            report_token: form.report_token,
            created_at: localTime(new Date()),
            items: items.map((item) => ({
                exercise_id: item.id,
                exercise_label: item.label,
                reason: item.reason.trim(),
            })),
        };
        return JSON.stringify(file, null, 2) + "\n";
    }

    /** "2027-03-14T18:22:00+01:00" */
    function localTime(now) {
        const offset = -now.getTimezoneOffset();
        const two = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
        const local = new Date(now.getTime() + offset * 60_000).toISOString().slice(0, 19);
        return `${local}${offset < 0 ? "-" : "+"}${two(offset / 60)}:${two(offset % 60)}`;
    }

    function done(text) {
        handedOver = true;
        byId("contest-done").textContent = text;
        byId("contest-done").hidden = false;
    }

    function create() {
        const text = content();
        if (text === undefined) {
            return;
        }
        const link = document.createElement("a");
        link.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
        link.download = `veto_${form.exam_code}_${form.report_token.slice(0, 8)}.json`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
        done(form.texts.created.replace("{file}", link.download));
    }

    async function copy() {
        const text = content();
        if (text === undefined) {
            return;
        }
        const field = byId("contest-text");
        field.value = text;
        field.hidden = false;
        let copied = true;
        try {
            await navigator.clipboard.writeText(text);
        } catch {
            field.select(); // some browsers copy only this way from a file
            copied = document.execCommand?.("copy") ?? false;
        }
        done(copied ? form.texts.copied : form.texts.copy_by_hand);
    }

    for (const box of all("[data-contest]")) {
        box.addEventListener("change", () => {
            const choice = choices.get(box.dataset.contest);
            choice.chosen = box.checked;
            choice.invalid = false;
            changed();
        });
    }
    for (const field of all("[data-reason]")) {
        field.addEventListener("input", () => {
            const choice = choices.get(field.dataset.reason);
            choice.reason = field.value;
            choice.invalid &&= letters(choice.reason) < form.min_letters;
            changed();
        });
    }
    byId("contest-check").addEventListener("click", () => byId("contest-dialog").showModal());
    byId("contest-close").addEventListener("click", () => byId("contest-dialog").close());
    byId("contest-create").addEventListener("click", create);
    byId("contest-copy").addEventListener("click", () => void copy());
    window.addEventListener("beforeunload", (event) => {
        if (!handedOver && chosen().length > 0) {
            event.preventDefault(); // the browser asks before the choice is lost
        }
    });

    if (form.deadline) {
        const [year, month, day] = form.deadline.split("-").map(Number);
        const late = new Date() >= new Date(year, month - 1, day + 1); // until that day's end
        for (const line of all("[data-late]")) {
            line.hidden = !late;
        }
        for (const line of all("[data-in-time]")) {
            line.hidden = late;
        }
    }
    for (const part of all("[data-form]")) {
        part.hidden = false;
    }
    for (const part of all("[data-no-form]")) {
        part.hidden = true;
    }
    show();
})();
