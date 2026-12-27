# Test material for the AI import of exercises

Made-up blank exam material, no student data: "Test 2: Grundlagen II" (m319), based on "Test 1:
Grundlagen" of the test data, with more kinds of exercises. Upload the files of one folder as
one import.

| Folder           | Files                                   | What it tries                                                                                        |
| ---------------- | --------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| `1-complete/`    | `exam.pdf`, `solutions.pdf`, `exam.tex` | Everything given: points, sample solutions and marking schemes (in `solutions.pdf` and the source)   |
| `2-exam-only/`   | `exam.pdf`                              | Points only: the solutions are written by the AI (pass 2)                                            |
| `3-no-points/`   | `exam.pdf`                              | No points: the AI proposes them ("points proposed")                                                  |
| `4-partial/`     | `exam.pdf`                              | Points only for 1–3; solutions for 1 and 3; a marking scheme for 1 only. Two planted mistakes below  |
| `5-screenshots/` | `page-1.png` … `page-3.png`             | Screenshots instead of a PDF (no PDF text: the AI reads the pictures)                                |
| `6-word/`        | `exam.docx`                             | A Word file: text, a code block, a table, the flowchart as an embedded picture, solutions at the end |
| `7-markdown/`    | `exam.md`, `flowchart.png`              | A Markdown source; the flowchart comes as a picture page                                             |

Every variant has 6 exercises: 1, 2a, 2b, 3, 4, 5 (exercise 2 only introduces 2a and 2b), with
4, 3, 2, 6, 5 and 2 points. Exercise 4 has a figure (a flowchart); exercise 3 a formula and a
table.

Planted mistakes in `4-partial/` (for the checks of pass 2): the sample solution of exercise 3
loops with `i < 100`, so it sums to 4950, not the 5050 it claims; the marking scheme of exercise
1 gives 2 + 1 = 3 of its 4 points.

Built by `uv run python tests/fixtures/imports/build.py` (from `backend/`; needs pdflatex and
pandoc) from `import-exam.tex`, `flowchart.tex` and `exam.md`.
