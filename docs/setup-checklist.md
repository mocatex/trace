# Setup checklist

Goes through a released TRACE on a fresh computer or user account, using only the [README](../README.md). The start scripts for Windows were never run on a real Windows computer, so do this there first. Use made-up exams.

Note the TRACE version, the system and its version, and for each problem what you saw (a screenshot helps).

**First start**

- [ ] Docker Desktop is installed and was opened once. On Windows it may ask for WSL 2 and a restart.
- [ ] The ZIP is unpacked. Windows: with "Extract All", not started from inside the ZIP.
- [ ] A double-click on the start file shows the warning described in the README, and TRACE starts after it.
- [ ] TRACE asks for the folder. A folder in OneDrive is refused.
- [ ] The texts in the window are in the computer's language, with correct umlauts.
- [ ] TRACE downloads and opens at <http://localhost:8723>.

**In TRACE**

- [ ] "Get started" shows the folder and the download of Claude Code. After logging in, Claude is ticked.
- [ ] Settings › AI › Self-test passes.
- [ ] "Show in Explorer" (or Finder) opens the data folder. The browser asks for permission the first time.
- [ ] After creating a class, a course and an exam and uploading a scan, "Scans in Explorer" opens that exam's scans.

**Later**

- [ ] After a restart of the computer, TRACE is there again once Docker Desktop runs.
- [ ] A second double-click on the start file just opens TRACE.
- [ ] Settings › General › Data folder › "Move …": a window asks for the folder, everything is there afterwards, and "Show in Explorer" opens the new one. Try a folder with a space and an umlaut in its name.
- [ ] Moving and then choosing "Cancel" (or "No") changes nothing.
- [ ] Rename the data folder and double-click the start file: TRACE asks where it is, and works once you choose the renamed one.
- [ ] Put the computer to sleep for a few minutes while TRACE runs: it works again afterwards.
- [ ] Update: install the version before this one, then "Update now". The page reloads and shows what's new; the exams are still there.
