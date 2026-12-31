# whodiffit

**It works there. It fails here. whodiffit?**

`whodiffit` is an open-source AI agent that finds why an API call works in one setup but fails in another, and proves the cause with tests.

https://github.com/user-attachments/assets/635839f0-5df9-4e31-ac49-b20fef1877ec

## The problem

A call works in Postman, but the same call from your code gets a 401. Or it works in the test environment and fails in production.

Comparing the two setups shows what is different. It does not show which difference broke the call. So people change one thing after another and guess.

## How it works

1. **Compare** a working setup with a failing one.
2. **Suggest** a cause. The AI agent uses the differences, logs and documentation.
3. **Test** it. Apply the change to the failing setup, and the opposite change to the working one.
4. **Report** the cause with evidence, or say that it could not be proven.

**AI suggests. Only repeatable tests verify.** A cause is called Verified only if the change repairs the failing setup and breaks the working one, twice. Every setting is then put back, and you are told if that fails.

## Results

On 56 made-up cases, with three runs each:

| | One AI prompt | Search without AI | AI agent |
| --- | --- | --- | --- |
| Correct diagnosis | 74.4% | 82.1% | **86.9%** |
| Correct cause proven, in provable cases | cannot test | 77.1% | **93.8%** |
| Wrongly labelled Verified | cannot test | 0 | **0** |
| Average time | 31 s | 92 s | 179 s |
| Average AI cost | $0.0009 | none | $0.0037 |

The agent is clearly better than one AI prompt. Its lead over the search in correct diagnoses is not clear. These cases say nothing certain about real APIs. [All results](docs/RESULTS.md) include the limits, a corrected scoring mistake, and an earlier check in which the search did better.

## Try it with a sample case

You need [uv](https://docs.astral.sh/uv/) and macOS or Linux. The sample runs on your own computer, with made-up credentials and no AI key.

1. Get the project, and start the practice API. It prints its port and keeps running.

   ```bash
   git clone https://github.com/mishra-bytes/whodiffit
   cd whodiffit
   uv sync --locked
   mkdir -p my-cases
   uv run python -m practice_api examples/missing-permission/practice-api.toml my-cases/requests.jsonl
   ```

2. Open a second terminal in the same folder and copy the case. In `my-cases/first-case/case.toml`, replace `8000` in both addresses with that port.

   ```bash
   cp -R examples/missing-permission/case my-cases/first-case
   ```

3. Run it. `whodiffit` asks before it sends anything.

   ```bash
   export CUSTOMER_A_TOKEN=made-up-token-for-7001
   export CUSTOMER_B_TOKEN=made-up-token-for-7002
   uv run whodiffit run my-cases/first-case --no-ai
   ```

The report shows that a missing permission is the cause, and how it was proven.

## With or without AI

- **`--no-ai`** is free, faster on average, and sends nothing to an AI model.
- **The AI agent** proved a correct cause more often. Set `ANTHROPIC_API_KEY` and leave out `--no-ai`. A case stops before the AI use that `whodiffit` measures can cost more than $2. You can change this limit.

## Commands

| Command | What it does |
| --- | --- |
| `uv run whodiffit check FOLDER` | Checks a case and lists the differences. Sends nothing. |
| `uv run whodiffit run FOLDER` | Finds the cause and writes a report |
| `uv run whodiffit report NUMBER` | Shows a saved report |
| `uv run whodiffit web` | Opens the local web page |
| `uv run whodiffit restore NUMBER` | Helps you put settings back after an interrupted run |

To use your own API, follow the [guide](docs/USAGE.md).

## Before you use it

- Use a test environment, never production.
- `whodiffit` hides the secrets that it recognises, but it can miss some. Never write a real key into a case.
- It can prove only a cause that it can change and test. See the [known limits](docs/USAGE.md#known-limits).

## Security and licence

Please [report security problems in private](https://github.com/mishra-bytes/whodiffit/security/advisories/new), not in a public issue.

Copyright (c) 2026 Aditya Mishra. Licensed under [AGPL-3.0](LICENSE). For a commercial licence, contact me through my [GitHub profile](https://github.com/mishra-bytes).
