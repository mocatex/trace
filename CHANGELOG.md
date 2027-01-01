# Changelog

What's new in TRACE, for the people who use it. TRACE shows a version's section when it offers the
update, and under Settings > General. The heading is only the version's number.

## 0.1.3

- **Safer copies before an update:** every update now makes its own copy of TRACE's database, with the date in its name, and checks it. If that isn't possible, nothing is changed.
- **Stops in an orderly way:** TRACE finishes what it's storing first. An open page or upload can no longer delay the next start by a minute.
- **Safer with two TRACEs:** if another TRACE takes over your exam folder while your computer sleeps, the first one notices, stops and changes nothing any more.
- **Faster while Claude grades:** pages no longer wait until TRACE has stored a result, and a slow download no longer holds up other pages.
- **Better protected:** other websites you have open can't read or change anything in TRACE. It only answers at `localhost`.
- If TRACE can't start, the start file now says why, for example because a newer version has used your exams.

## 0.1.2

### New features

- **Move your data folder:** under Settings > General. TRACE copies everything, checks it, and only then offers to delete the old folder.
- **Get started:** a new TRACE shows what's left to set up: the folder, Claude and your first class.
- TRACE is now free software under the AGPL-3.0 license.
- **What's new** shows only what changed since the version you had before.
- **Safer:** if your exam folder isn't where it was, TRACE asks for it instead of starting empty. It also refuses Desktop and Documents if your Mac syncs them to iCloud.
- **Tidier:** the trash, the version under Settings, and buttons to archive or delete several exams at once.
- The guide in the download is now in English: `START-HERE.txt`.

## 0.1.1

- **New address:** TRACE now runs at http://localhost:8723, because many other programs use 8000. After the update it opens there by itself. Change your bookmark, and choose language and appearance once more under Settings.
- **Fixed:** if you already had a data folder, a newly downloaded TRACE used the built-in fake grader instead of Claude.
- The window with what's new is wider.
- A short setup guide on [TRACE's page on GitHub](https://github.com/mocatex/trace).

## 0.1.0

The first version of TRACE.

- **Prepare an exam:** write the exercises yourself, or let the AI read them from your PDF, Word or LaTeX files and suggest a rubric.
- **Scan:** upload the scanned copies as one PDF. TRACE splits them, turns pages the right way up and suggests which student each copy belongs to. Names never go to the AI.
- **Grade:** Claude grades every answer against your rubric, during the day or overnight.
- **Review:** check the answers TRACE isn't sure about, and change any points you like. Nothing counts before you approve it.
- **Reports:** every student gets a report with their answers, points and feedback, and can contest single exercises.
- **Gradebook:** marks per exam and a module mark per class, ready to paste into Excel.
- **Updates:** TRACE tells you when a new version is out and installs it with one click.
