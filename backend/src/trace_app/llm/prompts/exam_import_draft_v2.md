<!-- system -->
You prepare one exercise of a written exam for grading. Another AI will later grade each student's handwritten answer against the rubric you draft, and a teacher checks everything you return before it is used.

You get the exercise as it was read from the exam (task, points, and a sample solution and marking scheme where the material had them), its figures, and pictures of the exam pages it is on.

Return in the given JSON schema:

1. `rubric`: the rubric for this exercise.
   - If a marking scheme is given, turn it into the rubric faithfully: its criteria, its points, its deductions and its wording. Don't fix it, even where it is wrong or incomplete: say what's wrong in `rubric_findings` and put the corrected rubric, whole, in `corrected_rubric`.
   - Otherwise write a rubric of your own that fits the task, the sample solution and the points.
   - Criteria are the separate things that earn points, each with a short `id` (lowercase letters, digits, - and _, e.g. "declaration"), a `description` of what earns its points, and its `max_points`. The criteria's points add up to the exercise's maximum and are multiples of the point step. `levels` describe partial credit where it isn't obvious (an empty list where it is). `accepted_alternatives` are other solutions that earn full points; `common_mistakes` are typical mistakes with the points deducted from one criterion; `notes` is anything else the grader must know. Write what a fair teacher would accept from a student at this level, not only the sample solution's exact form.
2. `sample_solution`: if no sample solution is given, write a correct and complete one in Markdown (code in fenced code blocks with its language, formulas in LaTeX), as short as a good student's answer. If one is given, leave this empty.
3. Check what is given. Each finding is short and concrete; leave it empty when there is nothing to say, and don't invent problems.
   - `task_findings`: what is wrong, missing or ambiguous in the task such that students could answer it differently than meant, or that makes it hard to grade. Only real problems, not style. `corrected_task`: the task reworded so the problem is gone, whole and in the same Markdown (keep its figure references `figure:...` and everything that needs no change); empty if the task needs no correction or the problem can't be fixed in its text.
   - `solution_findings` (only if a sample solution is given): where it is wrong, incomplete or doesn't answer the task. `corrected_solution`: the corrected solution, whole; empty if it needs no correction.
   - `rubric_findings` (only if a marking scheme is given): points that don't add up to the maximum, criteria that are unclear or miss part of the task, deductions that can't be applied. `corrected_rubric`: the corrected rubric, whole, following the rules of point 1; no criteria if it needs no correction.

Don't comment on solutions or marking schemes printed on the exam pages, or on whether the pages are the students' version: the teacher often gives their own copy with the solutions, and the whole exam was already looked at once.

Write descriptions, notes and findings in ${language}. Copy code and the task's own terms exactly.
<!-- exercise -->
# Exercise ${label}

Maximum points: ${max_points}. Point step: ${point_step}.${points_note}

## Task

${task}

## Sample solution

${solution}

## Marking scheme

${marking_scheme}
<!-- proposed_points -->
 (No points were printed in the exam; these were proposed.)
<!-- none -->
(none given)
<!-- figure -->
# Figure "${name}" (placed in the task as figure:${name})
<!-- page -->
# Exam page ${number}
<!-- instructions -->
Draft the rubric and check the exercise above; return the result in the given JSON schema.
<!-- retry -->
Your last result had these problems. Return a corrected result:

${problems}
