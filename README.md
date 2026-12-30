# TRACE

![TRACE in four steps: set how points are given, scan the exams, check what the AI graded, give every student a report](docs/images/overview.webp)

**Transparent, Reviewable AI Correction of Exams.** TRACE helps teachers grade scanned paper exams with AI:

1. You enter the exercises and how points are given, or let the AI suggest it from your exam file.
2. You upload the scanned exams.
3. The AI grades every answer. You check the results and change what you like.
4. Every student gets a report and can contest single exercises.

TRACE runs on your own computer, and your exams are stored only there. For grading, the answers go to Claude, but never the students' names.

## Get started

**You need**

- [Docker Desktop](https://www.docker.com/products/docker-desktop/), a free program that TRACE runs in. Install it and open it once.
- a [Claude](https://claude.ai) subscription (Pro or Max)

**Set it up**

1. **[Download TRACE](https://github.com/mocatex/trace/releases/latest):** click the file `TRACE-....zip` under "Assets" (not "Source code").
2. **Unpack it** and move the folder `TRACE` to where it can stay, for example your home folder. Not into OneDrive, iCloud or Dropbox.
3. **Start it** from that folder:

    |             | Start                          | The first time, your computer warns you                                                                                 |
    | ----------- | ------------------------------ | ----------------------------------------------------------------------------------------------------------------------- |
    | **Mac**     | double-click `start.command`   | Close the message, open System Settings › Privacy & Security, click "Open Anyway" at the bottom, and start TRACE again. |
    | **Windows** | double-click `start.bat`       | Click "More info", then "Run anyway".                                                                                   |
    | **Linux**   | run `./start.sh` in a terminal |                                                                                                                         |

4. **Choose where your exams are stored.** TRACE then downloads itself, which takes a few minutes, and opens in your browser.
5. **Log in:** in TRACE, open Settings > AI and click "Log in with Claude".

**From then on**

- **Open TRACE** at <http://localhost:8723>. It starts together with Docker Desktop. If it doesn't, start it like in step 3.
- **Update it** when "Update to ..." appears at the bottom left: click it, then "Update now". Your exams stay.
- **Grade overnight:** plug your computer in, leave it open, and keep it from sleeping. Mac: System Settings › Battery › Options, turn on "Prevent automatic sleeping on power adapter when the display is off". Windows: Settings › System › Power, set sleep to "Never" when plugged in.
- **Move your exams** to another folder under Settings › General › Data folder.
- **Something doesn't work?** [Report it](https://github.com/mocatex/trace/issues), but never attach real exams or student names: everyone can read it.

## For developers

Backend: Python, FastAPI, SQLite. Frontend: Vue, TypeScript. You need [mise](https://mise.jdx.dev) and Docker Desktop.

```sh
git clone https://github.com/mocatex/trace.git && cd trace
mise install                                       # Node.js, pnpm, uv and prek in the right versions
prek install                                       # git hooks
cp .env.example .env                               # without changes, a fake grader stands in for the AI
docker compose -f compose.dev.yaml up --build      # backend, reloads when the code changes
```

In a second terminal:

```sh
cd frontend
pnpm install
pnpm dev                                           # -> http://localhost:5173
```

Work on a branch and open a pull request into `main`. Test data goes to `data-dev/`; never put real exams there. Tests, releases and everything else: [docs/development.md](docs/development.md).

## License

[AGPL-3.0](LICENSE): you may use, change and share TRACE. If you share a changed version, or let others use it over a network, you must publish its source code under the same license.
