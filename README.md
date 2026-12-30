<div align="center">

# Dex

**Ask your database a question in plain English.** Dex writes the SQL, checks it, runs it and explains the answer. It can also download, clean and convert files.

[**Watch the video**](https://cdn.jsdelivr.net/gh/Parul2007/dex@main/docs/dex-video.mp4) · [**Project brief (PDF)**](docs/dex-brief.pdf) · [**Benchmarks**](benchmarks/README.md)

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-336791?logo=postgresql&logoColor=white)
![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-1B7F4B)

<a href="https://cdn.jsdelivr.net/gh/Parul2007/dex@main/docs/dex-video.mp4"><img src="docs/assets/video-preview.gif" alt="Dex turning a question into a checked query and an answer" width="820"></a>

</div>

## What it does

- **Answers questions.** You get the answer, the rows and the query, so you can check it.
- **Fixes its own mistakes.** If a query fails, Dex reads the error and tries again, up to three times.
- **Only reads your database.** A SQL parser and a read-only session stop every change.
- **Works on files.** It turns requests into pandas code and runs it in a sandbox.

![A question answered in the terminal](docs/assets/ask.png)

## Measured results

| | First version | Now |
| :--- | ---: | ---: |
| Questions answered correctly | 30 of 40 | **40 of 40** |
| Time to decide if a query is safe | 1.4 s, with an AI call | **0.2 ms, no AI** |
| Dangerous queries blocked | 40 of 40 | **40 of 40** |
| Dangerous Python that worked | 26 of 27 | **0 of 27** |
| Database description sent to the AI | 5,877 characters, with emails and phone numbers | **2,127, with no personal data** |
| AI calls to answer a question | 5 | **3** |

Both versions used the same model, Gemini 3.5 Flash-Lite. The tests were written for this project, on a small and tidy database. [Method, limits and scripts](benchmarks/README.md).

## How it works

```mermaid
flowchart TD
    A[Your request] --> B[Router]
    B -->|question| C[Write SQL]
    C --> D{SQL guard<br/>one SELECT only}
    D -->|allowed| E[(PostgreSQL<br/>read-only session)]
    D -->|refused, with the reason| C
    E -->|error| C
    E --> F[Word the answer]
    B -->|file job| G[Choose a tool]
    G --> H[Download from an API]
    G --> I[Write pandas code]
    I --> J{Sandbox<br/>checks and runs it}
    J -->|error| I
    J --> K[CSV, JSON or Parquet]
```

The model proposes, and ordinary code decides what may run.

- **SQL guard:** parses the query and allows a single `SELECT`. It finds writes hidden inside a `WITH` clause, and refuses system tables and functions that reach files.
- **Read-only session:** PostgreSQL refuses writes too. This alone isn't enough: `COMMIT; DROP TABLE ratings` gets past it.
- **Sandbox:** generated Python is checked first, then runs in a separate process without your API keys. Opening files, connections or programs is blocked.

## Try it

You need Python 3.12, PostgreSQL and an API key from Gemini (it has a [free plan](https://aistudio.google.com/apikey)), OpenAI or Anthropic.

```bash
git clone https://github.com/Parul2007/dex.git
cd dex
pip install -e .
cp .env.example .env     # add your key and database settings
createdb dex
dex --seed               # load the sample ride-sharing data
```

```bash
dex "Which city's riders took the most completed rides in 2025?"
dex "Use data/rides.csv. Keep completed rides and save the average fare per month as parquet."
dex --check "SELECT 1; DROP TABLE users"     # is this query allowed? No key needed
dex                                          # chat
```

![A file job](docs/assets/file.png)

To use your own database, change the settings in `.env`. A database user that can only read is the safest choice.

## Tests

```bash
pip install -e ".[dev]"
pytest
```

66 tests cover the guard, the sandbox, file handling and both agents. They don't need an API key.

## Known limits

- A query can run and still answer a different question from yours. Read the SQL before relying on a result.
- Up to 30 result rows go to the AI provider to word the answer.
- The sandbox stops mistakes and known attacks, but isn't a virtual machine. For code from people you don't trust, run Dex in a container.
- Databases with hundreds of tables would need a step that picks the relevant ones first.

## License

[MIT](LICENSE)
