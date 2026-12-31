# whodiffit: Architecture

**Status:** Frozen. Changes need the owner's approval.

This document says how whodiffit is built: the tools, the parts, the folders, the database and the web endpoints. [PRD.md](PRD.md) says what it must do. If the two disagree, PRD.md wins.

## 1. The shape

whodiffit is one Python application that runs on the user's computer. The command line and the web page are separate ways to start it. The practice API is a separate program. There is no hosted server and no login.

```mermaid
flowchart TD
    U[User] --> CLI[Command line]
    CLI --> INV[Investigation controller]
    INV --> LOOP[Agent loop]
    LOOP <--> AI[AI model]
    LOOP --> TOOLS[Five MCP tools]
    TOOLS --> READ[Setups, logs, docs, past cases]
    TOOLS --> RUN
    INV -->|starting checks and no-AI mode| RUN
    subgraph ENGINE[Test engine]
        RUN[Runner] --> GUARD[Safety guard and limits]
        GUARD --> CHG[Changes and undo]
        CHG --> HTTP[Request sender]
        HTTP --> CHECK[Result checks]
        CHECK --> PROOF[Proof and labels]
    end
    HTTP --> API[Approved test API]
    ENGINE --> DB[(SQLite)]
    INV --> DB
    READ --> DB
    DB --> WEB[Read-only web page]
```

**Who may do what**

| Part | Trusted | What it may do |
|---|---|---|
| AI model | No | Suggest causes, and ask for a tool by name |
| MCP tools | Yes | Check each request from the model, then pass it on |
| Agent loop | Yes | Call the model, save its steps, and enforce limits |
| Test engine | Yes | Run tests, undo changes and set labels |

"The agent" means the AI model working inside the loop. The model never gets SQL, file access, code execution or its own network access.

## 2. Rules that must never be broken

Every rule needs an automated test. TESTING.md defines those tests.

1. AI output alone never produces a Verified result.
2. Every request to the tested API passes the safety guard and the limits.
3. No change is made to a test server before its undo record is saved.
4. A change with an unknown outcome is treated as made, never as not made.
5. No new test starts on a target while a change from an earlier or abandoned test is unresolved.
6. A Verified result never relies on a test that was thrown out or not finished.
7. AI mode and no-AI mode use the same test engine.
8. One customer's credentials never go into another customer's request.
9. Nothing goes to the AI provider unless the user approved that kind of data and secrets are hidden.
10. The agent never sees the scoring answers or the practice API's fault controls.
11. The report never presents an AI suggestion as a proven cause.
12. Normal tests never use the requests or time kept for undoing changes.

## 3. Tools

| Need | Choice | Why |
|---|---|---|
| Language | Python 3.14 | One language for the agent, engine, web page and practice API |
| Packages | uv, with a lock file | Everyone installs the same versions |
| Data checking | Pydantic | Clear errors for a wrong setup file or a badly formed agent request |
| Sending requests | HTTPX2 | The maintained continuation of HTTPX, and already required by the MCP SDK |
| Agent tools | Official MCP Python SDK, version 2 line | The agent uses a standard tool format |
| Agent loop | Our own small loop | It is short, easy to test, and lets fixed code enforce every limit |
| Database | SQLite, through Python's built-in `sqlite3` | One local file and no server |
| Log and doc search | SQLite FTS5 | Exact words and error codes matter most, and it is part of SQLite |
| Command line | Typer | Small, and uses normal Python functions |
| Web page | FastAPI with Jinja2 templates | One application to install, with no separate JavaScript build |
| Practice API | FastAPI | Same tool as the web page |
| Tests and code style | pytest and Ruff | Common and simple |

Exact package versions live in `uv.lock`, not in this document.

**For coding agents:** version 2 of the MCP SDK uses `MCPServer` where older examples use `FastMCP`. Follow the current SDK documentation, not older examples.

## 4. How one investigation runs

1. **Lock.** Take the lock described below. If another investigation holds it, stop before sending anything.
2. **Load.** Read the case folder and check it. Stop with a clear error if something is missing.
3. **Check for leftovers.** If any earlier case left this target changed, refuse to test it until it is restored.
4. **Compare.** List the differences and the confirmed groups.
5. **Confirm the starting results.** The engine tests both setups. If they are not as expected, save the case as inconclusive and go to step 8.
6. **Ask for consent.** Show what may be sent to the AI provider and wait for the user's approval. In no-AI mode, skip this step.
7. **Investigate.** The agent reads, suggests causes and asks for tests. The engine checks, runs and labels them. In no-AI mode, the engine's own search does this step.
8. **Report.** Build the report from the saved results and save it.

If a test needs approval or a manual change, the investigation pauses and asks the user on the command line. Waiting counts towards the total time limit.

**Keeping tests apart**

- Only one investigation, scoring run or restore check can run at a time. An operating system file lock enforces this for every whodiffit process that shares the same local installation, whichever database file it uses. The system releases the lock if the program crashes.
- Within an investigation, one tool call and one request run at a time.
- The web page only reads, so it can stay open.
- Other people, or whodiffit on another computer, can still change the test environment. This is why the unchanged setup is checked before and after every repair or break test.

## 5. Folders

```text
whodiffit/
├── README.md
├── pyproject.toml
├── uv.lock
├── docs/                      PRD, ARCHITECTURE and the other documents
├── examples/                  sample case folders
├── whodiffit/
│   ├── cli.py                 F8  commands, approvals and prompts
│   ├── investigation.py       runs the steps in section 4, holds the lock
│   ├── case.py                F2  loads and checks a case folder
│   ├── compare.py             F3  differences and groups
│   ├── reader.py              F5  log and document search, quote checks
│   ├── past_cases.py          F6  finds similar cases
│   ├── report.py              F7  builds and saves the report
│   ├── limits.py              the only place that tracks and enforces limits
│   ├── redact.py              hides secrets
│   ├── db.py                  all database reads and writes
│   ├── schema.sql             database tables
│   ├── runner/                F4  the test engine
│   │   ├── runner.py          the only entry point to the engine
│   │   ├── guard.py           targets, approvals and allowed changes
│   │   ├── http.py            the only file that sends requests to the tested API
│   │   ├── checks.py          pass, target failure or unclear
│   │   ├── changes.py         records, makes, confirms and undoes changes
│   │   ├── repeats.py         repeat rules
│   │   ├── proof.py           repair test, break test and labels
│   │   └── search.py          search without AI
│   ├── agent/                 F1
│   │   ├── loop.py            calls the model and its tools, one at a time
│   │   ├── provider.py        the only file that talks to the AI provider
│   │   ├── tools.py           the MCP tools
│   │   └── instructions/      the agent's instructions, one file per revision
│   └── web/                   F8
│       ├── app.py             read-only endpoints
│       ├── templates/
│       └── static/
├── practice_api/              F9  local API, planted faults and expected results
├── evaluation/                scoring runs, the single-prompt version, acceptable answers
└── tests/                     same layout as whodiffit
```

**Import rules**, checked by an automated test:

- `runner/` never imports `agent/`.
- `agent/` reaches the rest of the application only through `tools.py`. The exceptions are `limits.py`, `redact.py` and `db.py`, which the trusted loop uses to enforce limits and save steps.
- `whodiffit/` never imports `practice_api/` or `evaluation/`.

## 6. What the user provides

One folder per case:

```text
my-case/
├── case.toml        what to test and what is allowed
├── working.json     the working setup
├── failing.json     the failing setup
├── logs/            optional
└── docs/            optional API documentation
```

| File | Contains |
|---|---|
| `case.toml` | API name and endpoint, pass check, failure check, approved targets, allowed changes, confirmed groups, limits, and whether the tested request changes data. It cannot change the repeat rules, which are fixed in TEST_ENGINE.md section 4. |
| `working.json`, `failing.json` | Settings, request, last known response and known permissions |

**Credentials** are never written in these files. The files hold only the name of an environment variable, such as `CUSTOMER_A_TOKEN`. If a change needs a fresh token, the user enters one for that same setup at a hidden prompt. It is kept in memory only.

Some APIs write a setting into a credential when they make it, such as a permission in a token. The server or manual change of such a setting says `new_credential = true` in `case.toml`:

- The change needs the user, so it counts as manual. The engine still makes and undoes a server change itself.
- After the change, the user makes a new credential for that same setup and types it at the hidden prompt. The approval question says so before anything is changed.
- It is used only for the tested request of that one test. Every check and every undo uses the first credential, so the user must not end that one.
- A credential that was already used in this case, in either setup, is refused. If the user gives none, or one that is refused, the test is not valid and the change is undone.
- It is hidden like every other credential and never saved.

### 6.1 Allowed changes

Each change is defined separately for each setup, because the two setups may need different steps. There are three kinds.

- **In the request**, such as a header. The engine edits its own copy of the request, so there is nothing to undo.
- **On the test server**, such as a permission. The definition must have every item below.
- **Manual.** The user makes the change. The definition says what to change, how to confirm it and how to undo it.

| A server change must define | Why |
|---|---|
| Difference | Links it to the comparison |
| Setup and approved target | Stops a change reaching the wrong customer |
| Original state check | Records the value to put back |
| Apply request | Makes the temporary change |
| Applied state check | Confirms it took effect |
| Undo request | Puts the original value back |
| Restored state check | Confirms the original value is back |
| Linked changes and their order | Handles settings that must change together, or a token that must be refreshed |

If any item is missing, the change is manual or not testable. If the original value is a secret, only a reference to it is saved. If it cannot be put back from a reference, the change cannot be automatic.

The agent picks from these definitions. It cannot write its own request, address or value.

### 6.2 When the tested request itself changes data

Undoing a setting does not undo a record that the tested request created. This applies to every time the request is sent, including the starting checks. The first release supports only two narrow cases, and `case.toml` must say which one applies.

| The tested request | What happens |
|---|---|
| Changes nothing | It runs normally |
| Creates something that can be found and removed | It runs after approval, if it meets the conditions below |
| Runs in a disposable environment, described by the user, where leftovers are safe | It runs after approval |
| Anything else, or not stated | whodiffit refuses the case |

To be found and removed, a created item needs all of these:

- **A marker chosen before sending**, such as a unique name. If the reply is lost, the item can still be found.
- **A saved record** before the request is sent, using the same states as section 7.
- **A cleanup request and a check** that the item is gone.
- **Requests and time kept in reserve** for the cleanup.

If cleanup cannot be confirmed, the target is blocked, as in section 7.

## 7. How a change is made and undone

`runner/changes.py` moves each change through these states. Each state is saved before the next action starts.

| State | Meaning |
|---|---|
| `recorded` | The original value and undo steps are saved. Nothing has been sent. |
| `attempted` | The change is about to be sent, or the user is about to be asked to make it. |
| `applied` | A check confirmed the change. |
| `unknown` | A timeout, crash or error means nobody knows whether it happened. |
| `undoing` | The undo is about to be sent, or the user is about to be asked to do it. |
| `restored` | A check confirmed the original value is back. |
| `not_restored` | Restoring failed or could not be confirmed. Testing is blocked. |

**Rules**

- A group of settings has one record per setting, so a half-finished group can be undone correctly.
- After an unknown outcome, read the current value before doing anything else. Never simply send the change again.
- Changes are undone in this order: first the ones that whodiffit made, then the manual ones, each with the last change first. The user is asked to undo a manual change only after the undo of every server setting was tried. This also applies to a confirmed group in which the server setting comes first. A person can take longer than the time held back for undoing, so no server setting waits for a person.
- If a set has a manual change and at least one other setting, undoing one can touch the other. So after the last undo, every setting of the set is checked once more. Only if all of them show their original value are they saved as `restored`. Until then, a setting that is already back is saved as `not_restored`, so the target stays blocked.
- If undoing a server setting fails or its outcome is unknown, the user is still asked to undo the manual change. The target stays blocked, and `whodiffit restore` shows what to put back.
- Only `restored` unblocks a target. A block covers the target (host and customer), so it also applies to new cases that use it.

**When an unknown change counts as finished**

A late request can still take effect after a timeout, however many checks look normal. So an unknown change is settled only by one of these:

- the API's own status check says the operation finished or was cancelled
- a check shows that the change took effect, and the API's documentation establishes that this operation can have no further effects
- the API's documentation gives a true upper limit on how long the operation can stay active, and that time has passed. A client timeout or a usual response time does not count.
- the user confirms, from the provider or its audit log, that the operation ended, and this confirmation is saved

After that, the change is undone if needed, and a check must show the original value. Until both are true, the target stays blocked. Normal-looking readings are saved as supporting evidence, but they never settle it alone. If nothing can settle it, the user needs a different test target.

## 8. How a label is decided

One test covers one setup and one set of changes, in this order:

1. Check the unchanged setup.
2. Make the change and confirm it.
3. Send the tested request, repeated under the fixed repeat rules.
4. Undo the change and confirm it.
5. Check the unchanged setup again.

If the tested request creates an item, each item is removed and confirmed gone before the next step.

**Valid is not the same as successful.** A test is valid when steps 1, 2, 4 and 5 went as planned, so its result can be trusted. The result itself can support the idea or contradict it.

| What happened | Supports the idea? | Valid test? |
|---|---|---|
| The change was made, and the expected result followed | Yes | Yes |
| The change was made, and nothing improved | No | Yes |
| The change could not be confirmed | Not known | No |
| The unchanged setup behaved differently before or after | Not known | No |
| The test did not finish | Not known | No |

A valid test that contradicts an idea is kept and used as evidence.

Search tests may skip steps 1 and 5 to save requests. They only point to a likely cause. That cause still needs a full repair test and break test.

**A cause is labelled Verified only after its repair test and its break test are both finished, both valid, and both gave the expected result.** That includes steps 4 and 5 of both.

`runner/proof.py` works out labels from saved rows only. Running it again on a saved case must give the same label, without the AI provider or the tested API.

### 8.1 Checking results after secrets are hidden

The pass and failure checks run on the response after secrets are hidden, which is the same version that is saved. Hiding a value must never make two different answers look the same.

- Each hidden value gets its own name within a case, such as `[CUSTOMER_A_ID]` and `[CUSTOMER_B_ID]`. The same value always gets the same name.
- The user confirms the checks against this version of the responses.
- When a case is loaded, the checks run on both last known responses. The working one must be a pass and the failing one must be the target failure. If not, the case is rejected.
- If a check reads a hidden value it does not name, the result is unclear. Two hidden values are never treated as a match just because both are hidden.

## 9. What the AI provider may see

Before the first AI call, the user sees the kinds of data below and approves or refuses each one. The choice is saved.

| Kind of data | Default |
|---|---|
| Setups and their differences | Asked |
| Named log files | Asked |
| Named document files | Asked |
| Test results and new responses from this case | Asked |
| Past cases | Off, unless the user turns it on |

- Tools return only approved kinds of data. Anything else needs a new approval.
- Secrets are hidden in every message to the provider, including later tool results.

## 10. Limits

`limits.py` is the only place that tracks the four limits: request attempts, agent steps, AI spending and total time. Work is reserved there before it starts. If the reservation is refused, the work does not happen.

| Work | How it counts |
|---|---|
| Starting checks, tests and repeats | One attempt each, counted before sending |
| Retries | Separate attempts. The HTTP library's own retries are off. |
| Redirects | Never followed. The redirect itself is the response. |
| Undoing and confirming | Uses a separate reserve that nothing else can use |
| AI calls | The highest cost the call could have is reserved first, along with a step and time. If it does not fit, the call is refused. |
| Waiting for the user | Counts towards total time |

- A request counted just before a crash stays counted, even if it was never sent.
- If the highest cost of a call cannot be worked out in advance, whodiffit refuses to use that AI model and offers no-AI mode. The spending limit is always a hard limit.
- The `restore` command has its own small limit for checking requests. The user approves it each time, and it never raises the limits of the original case.
- If time runs out while a manual change is still in place, that change is marked `not_restored`.

## 11. Agent tools

The agent has five MCP tools. They run inside the same process, so no network port is opened.

| Tool | What it does |
|---|---|
| `compare_setups` | Returns the differences and groups |
| `search_evidence` | Searches approved logs and documents, and returns quotes with their source |
| `find_past_cases` | Returns similar finished cases with their labels, if the user allowed it |
| `suggest_cause` | Saves a suspected cause with its reason, evidence and suggested fix |
| `run_test` | Asks the engine to test a saved cause, or to search without AI |

No tool sets a label, approves a test or raises a limit. INVESTIGATOR.md defines the inputs, the outputs and the agent's instructions.

## 12. Database

There is one SQLite file, by default at `~/.whodiffit/whodiffit.db`. Secrets are hidden before anything is written to it.

| Table | Purpose | Main fields | Belongs to |
|---|---|---|---|
| `cases` | One investigation | `id`, `name`, `api`, `endpoint`, `failure_status`, `failure_code`, `rules_json`, `mode`, `state`, `stop_reason`, `started_at`, `finished_at` | |
| `setups` | The working and failing setups | `id`, `role`, `target`, `content_json` | `cases` |
| `differences` | One difference between the setups | `id`, `path`, `working_value`, `failing_value`, `change_type`, `changes_every_run` | `cases` |
| `change_sets` | One or more differences changed together | `id`, `group_kind` (`confirmed`, `suggested` or empty) | `cases` |
| `change_set_members` | Which differences are in a set | `change_set_id`, `difference_id` | `change_sets`, `differences` |
| `causes` | A suspected cause and its label | `id`, `suggested_by`, `reason`, `suggested_fix`, `label`, `label_reason`, `repair_test_id`, `break_test_id` | `cases`, `change_sets` |
| `evidence` | A quote that supports a cause | `id`, `source_file`, `start_line`, `end_line`, `quote` | `causes` |
| `tests` | One test, as in section 8 | `id`, `kind` (`start`, `repair`, `break` or `search`), `state`, `result`, `valid`, `invalid_reason`, `finished_at` | `cases`, `setups`, `change_sets`, and `causes` if it tests one |
| `requests` | One request attempt | `id`, `sequence`, `purpose`, `limit_used` (`normal`, `reserve` or `restore`), `repeat_number`, `sent_at`, `result`, `request_json`, `response_json`, `error` | `cases`, `tests` if part of one, and `changes` if it makes, checks or undoes one |
| `changes` | One changed setting, or one item created by the tested request | `id`, `kind` (`setting` or `created_item`), `target`, `marker`, `made_by`, `state`, `original_value`, `undo_steps`, `settled_by`, `updated_at` | `tests`, `setups`, and `differences` if it is a setting |
| `approvals` | One decision by the user | `id`, `kind`, `scope_json`, `decision`, `decided_at` | `cases`, and `tests` if it covers one |
| `steps` | One agent step | `id`, `number`, `kind`, `content_json`, `cost`, `instructions_file` | `cases` |
| `reports` | The saved report | `case_id`, `content_json`, `markdown` | `cases` |
| `source_text` | Searchable copy of logs and documents, with secrets hidden (FTS5) | `case_id`, `source_file`, `start_line`, `text` | `cases` |

`requests.purpose` is one of: `before`, `read_original`, `apply`, `confirm_applied`, `test`, `undo`, `confirm_restored`, `after`, `cleanup` or `confirm_cleanup`. `sequence` gives the exact order within a case. Together with `changes` and `approvals`, it shows every step of a test in order.

**Keeping the data correct**

- Foreign keys are on. A case has one working and one failing setup, a difference path appears once per case, and step and sequence numbers do not repeat.
- Each change of state is one transaction. It is fully written to disk before any request is sent: `synchronous=FULL`, plus `fullfsync` on macOS.
- Write-ahead logging lets the web page read while an investigation writes. The lock in section 4 means there is only one writer.
- The schema version is stored in the file. A newer or unknown version stops the program with a clear error.
- A missing value is stored as SQL `NULL`. An explicit JSON null is stored as the text `null`.

**Rules**

- `rules_json` holds the pass check, failure check, approved targets, allowed changes, repeat rules and limits. It is saved at the start and does not change during the case.
- `causes.label` is written only by `runner/proof.py`.
- Past cases are found by exact match on `api`, `endpoint`, `failure_status` and `failure_code`. Only finished cases are returned.
- Scoring runs use a separate database file, so their results never appear as past cases.

### 12.1 Database upgrades

- The database file stores a schema number. Until whodiffit may be used with a real test account, a change to the schema needs no upgrade step, because only test data exists.
- From then on, each schema change adds one numbered upgrade step. Old steps are never edited.
- Only `whodiffit run` and `whodiffit restore` upgrade a database, while they hold the lock. Other commands say that an upgrade is needed and change nothing.
- Before an upgrade, the program makes a copy with **SQLite's own backup function**. Copying the file is not safe, because recent changes may still be in a second file beside it. The whole upgrade is one transaction, so if it fails, the old database is unchanged and nothing is sent.
- **Blocked targets must still be blocked after an upgrade.** A test upgrades a database from every earlier schema number that needs an upgrade step, and checks this.
- A database with a newer number than the program knows is refused.

## 13. Commands

| Command | What it does |
|---|---|
| `whodiffit check my-case/` | Checks the case folder and lists the differences. Sends nothing. |
| `whodiffit run my-case/` | Runs a full investigation |
| `whodiffit run my-case/ --no-ai` | Uses only the engine's own search |
| `whodiffit report <case-id>` | Shows a saved report |
| `whodiffit restore <case-id>` | Shows how to undo leftover changes, then checks that they are undone |
| `whodiffit web` | Opens the local web page |

`restore` never makes changes itself. The user follows the instructions, and the command then sends only checking requests that change nothing, through the same safety guard and its own limit.

To check, `restore` asks for the original case folder, because the real customer ID is never saved. It compares the folder with the saved fingerprints of the target and of the approved undo plan. If anything that matters for undoing is different, it refuses the folder before it asks for approval or sends anything. What to put back always comes from the saved plan, never from the folder. It lists the leftover changes in the order in which to undo them, and saves them as `restored` only if the checks show that all of them are back.

## 14. Web endpoints

The web page only reads, and opens the database in read-only mode. Investigations, approvals and manual changes happen on the command line.

| Endpoint | Returns |
|---|---|
| `GET /` | Page: list of cases |
| `GET /cases/{id}` | Page: steps, tests, labels and report for one case |
| `GET /api/cases` | All cases, as JSON |
| `GET /api/cases/{id}` | One case with its differences, causes and tests |
| `GET /api/cases/{id}/steps?after={number}` | New steps since the last one shown |
| `GET /api/cases/{id}/report` | The saved report |

An unknown case returns 404. While a case is running, the page asks for new steps every two seconds. The server accepts connections only from the same computer.

The practice API has its own endpoints, described in TESTING.md.

## 15. Outside services

| Service | How it connects |
|---|---|
| AI provider | Through `agent/provider.py` only. The provider is not chosen yet. |
| Tested API | Through `runner/http.py` only, to approved targets |
| Salesforce demo, if included | As a normal case folder, with no special code |

## 16. When something goes wrong

| Problem | What happens |
|---|---|
| The program crashes | The case is marked as stopped and does not resume. Its unfinished test is not valid. Any change not marked `restored` blocks that target until `restore` confirms it. |
| A change times out | Its state becomes `unknown`, and the target is blocked until section 7 says it is settled |
| The AI provider fails | The agent stops. Finished tests and labels are kept, and the report says why it stopped. |
| The tested API stops responding | The result is unclear. The engine still tries to undo any change. |
| A limit is reached | No new work starts. Changes are undone from the reserve, and the report is written. |

## 17. Where the details go

| Topic | Document |
|---|---|
| Agent instructions, tool inputs, memory, working out AI costs, and keeping quotes traceable to their source | INVESTIGATOR.md |
| Search method, repeat rules and limit values | TEST_ENGINE.md |
| Separate HTTP clients for each setup, and how differences are represented | TEST_ENGINE.md |
| Checking the full address, customer and credential of each request | SECURITY.md |
| Secrets, consent and protecting the local web page | SECURITY.md |
| Practice API, faults, scoring and hiding the answers from the agent | TESTING.md |
| Tests for the rules in section 2 | TESTING.md |
| Database upgrades | Section 12.1 |

## 18. Open decisions

Nothing here is settled. Coding agents must ask the owner, not choose.

| Decision | Proposal | Needed before |
|---|---|---|
| AI provider and spending limit | None yet | Building the agent |
| Default values for the four limits | None yet | Writing TEST_ENGINE.md and INVESTIGATOR.md |
| Web page tools | FastAPI with Jinja2, as in section 3 | Building the web page |
| Whether to include a Salesforce demo | If included, build it after the practice API works | Planning the build |
| Licence | AGPL-3.0 | Making the repository public |
