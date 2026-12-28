# whodiffit: Testing

**Status:** Frozen. Changes need the owner's approval.

This document says how whodiffit is tested, how the practice API works, and how the scoring is done. It covers `tests/`, `practice_api/` and `evaluation/`. [PRD.md](PRD.md), [ARCHITECTURE.md](ARCHITECTURE.md), [TEST_ENGINE.md](TEST_ENGINE.md), [INVESTIGATOR.md](INVESTIGATOR.md) and [SECURITY.md](SECURITY.md) win if anything here disagrees with them. The one exception is `CF-04` in section 2.2, which clarifies SECURITY.md.

Two questions are kept apart:

- **Tests** ask: does the program follow its rules? They give the same answer every time.
- **Scoring** asks: is the agent useful? It uses a real AI model, so its answer can vary.

## 1. The kinds of test

| Kind | What it runs against | When |
|---|---|---|
| **Unit** | One part, with no network | Every change |
| **Engine** | A fake request sender in memory, with thousands of made-up faults | Every change |
| **Practice** | The practice API on this computer | Every change |
| **Agent** | A scripted model that returns prepared replies | Every change |
| **Crash** | The real program, stopped by force at chosen moments | Every change |
| **Real model** | A chosen AI model and the practice API. Costs money. | Only when the owner starts it |
| **Scoring** | All three versions on the scoring cases. Costs money. | Only when the owner starts it |

`uv run pytest` runs the first five. The last two never start by themselves, and never on a pull request.

**Rules for the first five kinds**

- No real credentials, and no AI provider key.
- No connection outside this computer. A test that tries one fails.
- Each test has its own empty home folder, so it never touches the user's `~/.whodiffit/`.
- Random tests use fixed seeds and print the seed when they fail.
- Tests never wait for a real limit. They use a clock that the test controls, or a very short limit.
- Tests for certificates, redirects and network addresses use small local servers and a made-up name lookup.

**Rules for the two paid kinds**

- They use one real credential, the key of the AI provider that the owner approved. The only connection outside this computer is to that provider.
- They have a spending limit and a time limit, set by the owner before the first AI call (section 7.4).
- They never run on GitHub, on a schedule or as part of another command.

**Rules for every kind**

- The tested API, its customers and their credentials are always made up.
- **A test is never weakened, skipped or deleted to make a change pass.** If a test looks wrong, ask the owner.

The tests run on Linux and macOS, because file permissions, locks and safe writing to disk differ between them. The README may say that macOS works only after these tests pass on macOS in GitHub's checks. Windows is not supported in the first release.

## 2. What must be tested

### 2.1 The rules that must never be broken

These are the 12 rules in ARCHITECTURE.md section 2.

| Rule | Test |
|---|---|
| 1. AI output alone never gives Verified | A scripted model claims proof in every field it can write. No label changes. |
| 2. Every request passes the guard and the limits | Only `http.py` can open a connection to the tested API. Every request in the practice API's own log has its own row in the `requests` table. |
| 3. No server change before its undo record is saved | When a change arrives, the practice API's log is compared with the saved record. The record is always earlier. |
| 4. An unknown outcome is treated as made | A change request times out after it was carried out, and again without being carried out. Both are `unknown`. |
| 5. No new test while a change is unresolved | The target is refused in the same case, in a new case and after a restart |
| 6. Verified never relies on an invalid or unfinished test | Each of the four tests is made invalid, and then unfinished, one at a time. None gives Verified. |
| 7. Both modes use the same engine | The same cause gets the same requests and the same label with and without AI |
| 8. Credentials never cross between customers | Each customer's token is unique. The practice API's log never shows one with the other customer. |
| 9. Nothing goes to the AI without consent and hiding | Every message to the scripted model is saved and searched for planted secrets and refused kinds of data |
| 10. The agent never sees answers or fault controls | The same saved messages are searched for the answers, the fault names and the control settings |
| 11. The report never presents a suggestion as proven | Reports with a wrong AI note are checked. The note is only under "Written by the AI, not checked". |
| 12. Normal tests never use the undo reserve | Cases run until each limit is reached. The full reserve is always left for the undo. |

The import rules in ARCHITECTURE.md section 5 also have a test. It reads the imports of every file.

### 2.2 The tests the other documents ask for

The frozen documents already list the situations that need a test. They are not copied here. Each row gets an ID from its order in its table. Group headings do not count.

| IDs | Table | Rows |
|---|---|---|
| `TE-01` to `TE-21` | TEST_ENGINE.md section 11 | 21 |
| `IN-01` to `IN-29` | INVESTIGATOR.md section 10 | 29 |
| `SE-01` to `SE-57` | SECURITY.md section 11 | 57 |
| `CF-01` to `CF-07` | The seven rows below | 7 |

**From the final reviews**

| ID | Situation | Required behaviour |
|---|---|---|
| `CF-01` | A set was already used in a search test, and the agent suggests it as a cause | Only a repair or break test moves a cause to the testing stage. The cause can still be proven, once. |
| `CF-02` | A search, or making a set smaller, runs hundreds of tests | The tool returns a complete, valid summary within 8,000 characters. The report has every test. |
| `CF-03` | A quote comes from the middle of a long line, and the same words appear twice in that line | The quote is checked at its saved start and end positions, counted in characters of the saved copy |
| `CF-04` | Two customer IDs differ only in capital letters | They are two different targets, and a block on one does not block the other. Only if `case.toml` says that this API ignores capitals are they the same target. If an ID contains letters and `case.toml` does not say which, the case is refused with a clear error. |
| `CF-05` | A customer is blocked. A new case writes its ID with other capitals, and the two cases disagree about whether the API ignores capitals. | The new case is refused, whichever of the two says that capitals are ignored |
| `CF-06` | The scoring program picks the final diagnosis and repair | Each is chosen on its own. The same saved case always gives the same answer. A cause contradicted by a valid break test is never the diagnosis, and one contradicted by a valid repair test is never the repair. |
| `CF-07` | The free tests run while a `scoring/` folder exists | Nothing in it is read, and the output does not mention it |

**No row can be forgotten.** Each test names the IDs it covers. `tests/required_tests.toml` says which part of the program needs which IDs, and which parts are done. One extra test reads the tables and that file, and fails if any ID of a finished part has no test. That shows only that a test exists. A person must still check that it tests the right thing.

### 2.3 The features

F1 to F9 are done when the check in PRD.md section 6 passes. Each has at least one test that runs the feature from start to finish, named `test_f1_...` to `test_f9_...`. F1 also needs the real model check in section 6.

## 3. Testing the engine

**Against the simulator.** `simulation/engine_sim.py` is a separate, small version of the same rules. For request-only changes and correct replies, the real engine and the simulator run the same faults. They must find the same set and give the same labels. If they differ, one of them is wrong. A different number of requests must be explained.

**Random faults.** The fake sender uses a table that gives a result for every combination of up to seven units. Two things must hold for thousands of such tables:

- With correct replies, a Verified set always repairs the failing setup and breaks the working one in the table.
- If all five conditions in TEST_ENGINE.md section 8 hold, a Verified set is found.

**Unstable replies.** The kinds in TEST_ENGINE.md section 8 are run with fixed seeds. A test cannot demand zero false Verified results here, because the simulation itself had one in about 34,100. So each fixed seed has a saved expected result, and any change must be explained.

**Labels from saved rows.** After every practice test, `proof.py` runs again on the saved rows alone. It must give the same label.

### 3.1 Crash tests

The program runs as a separate process and is stopped with `SIGKILL`, which gives it no time to clean up. It is stopped at each of these moments, for making a change, undoing it, and creating an item:

1. just before the state is saved
2. after the state is saved, before the request is sent
3. after the request is sent, before the reply arrives
4. after the reply arrives, before the next state is saved

After each restart:

- the case is marked as stopped, and its unfinished test is not valid
- if anything might still be changed, the target is blocked and the user is told what to put back
- a request with an unknown outcome must first be settled, as in ARCHITECTURE.md section 7. Reading the original value before that does not unblock the target
- once it is settled, only a check in `whodiffit restore` that shows the original value unblocks the target
- the request limit still counts everything reserved before the crash

These tests do not show what happens when the power fails. For that, a test only confirms that the database settings in ARCHITECTURE.md section 12 are on.

## 4. The practice API

The practice API is a small shop service on `127.0.0.1`. It behaves like a normal API with customers, tokens, permissions, settings and orders. It is a separate program, and whodiffit treats it like any other API.

### 4.1 Endpoints

| Endpoint | Use |
|---|---|
| `GET /v1/customers/{customer}/orders` | A tested request that changes nothing |
| `POST /v1/customers/{customer}/orders` | A tested request that creates an item. It accepts a marker. |
| `GET /v1/customers/{customer}/orders?marker={marker}` | Finds a created item |
| `DELETE /v1/customers/{customer}/orders/{order}` | Cleans up a created item |
| `GET /v1/customers/{customer}/settings/{name}` | Reads a setting or permission |
| `PUT /v1/customers/{customer}/settings/{name}` | Changes a setting or permission |

Every request needs the customer's own made-up token. Errors are JSON with a status, a code and a message, as in real APIs.

### 4.2 Faults and controls

- **A fault is a file that is read when the practice API starts.** There is no endpoint to read or change it.
- The program that started the practice API can also control it through a private pipe. Tests and scoring use this to make a "manual" change, or to take the user's place.
- The practice API writes its own log of every request it receives. Only the tests read it. It shows what was really sent, whatever whodiffit has saved.

**Behaviours a fault file can switch on**

| For | Behaviour |
|---|---|
| Finding causes | Any rule over the settings, a different error for half-changed setups, a hidden setting that cannot be changed |
| Unstable replies | A fixed, repeating pattern of wrong or unclear replies, bursts, a change of behaviour partway through |
| Changes | A delay before a change works, a request that times out but still takes effect later, an undo that fails |
| Rate limits | A rate-limit reply with a waiting time, short or very long |
| Security | Redirects, very large and very slow replies, control characters, planted secrets, and text that tries to instruct the agent |

The same fault file and the same requests always give the same replies.

### 4.3 What one practice case contains

```text
practice_api/cases/scoring/case-014/
├── case/            what whodiffit gets: case.toml, working.json, failing.json, logs/, docs/
└── fault.toml       what the practice API gets: the rule and its behaviours

evaluation/answers/scoring/case-014.toml    what only the scoring program gets
```

- Development cases are in folders named `development/` instead of `scoring/`.
- **The case folder must not give the answer away.** Case names are numbers. Logs and documents hold the kind of clues a real case would have. Some help, some mislead, and some have nothing to do with the failure.
- **Every fault lists its setups and expected results.** It gives the result for every combination of the settings that matter. All other settings must make no difference. A test sends these requests and checks the replies, with the other settings changed at random.
- **The answer file** says whether the fault can be proven, and lists every acceptable cause and repair.

## 5. The cases

The seven kinds come from PRD.md section 6.

| Kind | Example |
|---|---|
| One cause | A missing permission |
| Combined causes | An old API version fails only together with a certain region |
| Independent causes | A missing permission and a wrong setting each cause the failure |
| One setting hiding another | A changed setting stops the failure from appearing |
| Intermittent failure | The failure is missing from a few replies, in a fixed pattern |
| Misleading obvious cause | The error or a log points to the wrong setting |
| Cannot be proven | The cause is hidden at the provider, or a change is not allowed |

There are two separate sets:

| Set | Cases | Use |
|---|---|---|
| **Development** | 14, two of each kind | Building and improving the agent |
| **Scoring** | 56, eight of each kind | The final comparison only |

Across each set, the number of differences, automatic and manual changes, settings on the server, and helpful and misleading clues all vary.

**Keeping the scoring set fair**

1. The development cases are used while the agent's instructions are being improved.
2. These are then fixed and saved together: the code commit, whodiffit's instructions, the prompt of version 1, the model and its settings, the limits, the number of repeats, the budgets and the scoring rules.
3. Only after that are the scoring cases written. The person or coding agent who writes them works from this document, and has not worked on the agent's instructions.
4. Each scoring case is checked without AI: the expected results are right, and the answer is not in the case folder.
5. The scoring run happens once. If the agent is changed afterwards, the old result stays published, and a fair new result needs new cases.

**What 56 cases can show**

- The set is designed to show fairly large differences between versions. Smaller ones may not be visible.
- How well it shows a difference of 25 points depends on how often two versions disagree on the same case. In a simple yes-or-no calculation, the chance of finding it is about 71% if they disagree on half of the cases, and about 53% if they disagree on three quarters.
- If no false Verified result appears in 56 cases, the true rate for cases like these could still be about 5%. With 15 cases it could be 18%.
- The cases are made up and chosen by us. They are not a random sample of real failures, so these numbers say nothing about the error rate on real APIs.

The published report must say all four.

## 6. The first check with a real model

Before the whole agent is built, a small check on the 14 development cases shows whether the idea works. Each case runs three times with each of the three versions in section 7. It measures:

- how often the first idea is right
- AI calls, tokens, real cost and time
- requests saved or added, compared with the search without AI
- cases Verified, and false Verified results
- how often the search without AI was needed

For F1, the saved steps must also show one case finished without help, and one with a misleading clue where the first idea was dropped after a test contradicted it.

In the simulation, with one cause, a first idea had to be right more than about 55% of the time to save requests (INVESTIGATOR.md section 1). That number belongs to that simple simulation. It is something to compare with, not a pass mark. What counts is whether requests are really saved on these cases. If they are not, the owner decides what to do before more is built.

## 7. Scoring

### 7.1 The three versions

| Version | Gets | How it runs |
|---|---|---|
| **1. One AI prompt** | The same setups, differences, starting results, logs and documents, with secrets hidden, in one message | One AI call and no tools. More calls only after a failed reply. |
| **2. Search without AI** | The same case | `--no-ai` |
| **3. whodiffit** | The same case | The full agent |

- Versions 1 and 3 use the same model and settings, and the same highest cost for each run.
- Versions 2 and 3 use the same changes, checks, limits, repeat rules and starting setups.
- Every run starts with a fresh practice API and an empty database, so past cases never help.
- Approvals and manual changes follow SECURITY.md section 3.1. The scoring program answers yes to every test that is defined with the case.

**Rules for version 1.** It must be a fair opponent, not a weak one.

- Its prompt is a file in `evaluation/`. It is improved on the development cases, like the agent's instructions, and then fixed.
- It answers in a fixed form: one diagnosis, one repair, `firm` or `suspected`, and a short reason. The diagnosis and the repair are lists of difference IDs. An empty list means "none of these differences".
- The reply has the same size limit as in version 3. After a failed or badly formed reply it may try again, at most twice. After that, the run counts as "no answer".
- **Nothing is cut to fit.** Every case must fit in one message for the chosen model. This is checked before scoring, and a case that is too large is changed before anything is run on it.

### 7.2 The three outputs that are scored

Knowing the cause and proving it are different things. An agent can be right about a missing permission and still not be allowed to test it. So each run gives three separate outputs.

| Output | Question | Versions |
|---|---|---|
| **Final diagnosis** | Is the named cause right? | All |
| **Final repair** | Would the named change fix the failing setup? | All |
| **Verified findings** | Did the tests really prove what they say? | 2 and 3 |

**One final diagnosis and one final repair for each run.** Other ideas earn nothing, even if one was right. The number of ideas suggested is reported, so guessing many causes is visible.

Version 1 names both itself. For versions 2 and 3, code takes them from the saved results. It uses the first row that applies:

| | Final diagnosis | Final repair |
|---|---|---|
| 1 | The Verified set, after the engine finished making it smaller | The same set |
| 2 | The latest cause whose break test worked in a valid test | The latest cause whose repair test worked in a valid test |
| 3 | Version 3 only: the latest cause the agent suggested that is not Ruled out | The same cause |
| 4 | None | None |

**How the table is used**

- The diagnosis and the repair are chosen independently. Go down the table once for each column.
- "Latest" always gives one answer: the finished test with the highest ID in rows 1 and 2, and the cause with the highest ID in row 3.
- A cause that valid evidence contradicts cannot be the final answer. It is not the diagnosis if any valid break test of that exact set gave a pass. It is not the repair if any valid repair test of it gave the target failure.

A diagnosis is **firm** in versions 2 and 3 only if it is Verified. Otherwise it is only suspected.

**How they are scored**

| Measure | Rule |
|---|---|
| **Correct diagnosis** | It is exactly one of the listed causes. For independent causes, each one alone and all of them together are listed. If the cause is hidden at the provider, only "none" is right. |
| **Correct repair** | It is exactly one of the listed repairs. For independent causes, that is all of them together. |
| **Right, with extras** | It contains a listed answer and extra settings. This counts as wrong above, and is shown separately. |
| **Correct "no firm answer"** | The case cannot be proven, and the diagnosis was not firm |
| **Correct Verified finding** | By the fault's rule, the set repairs the failing setup and breaks the working one |
| **False Verified finding** | It was labelled Verified, and by the fault's rule it does not do both |
| **False "could not be removed"** | The report says no single unit could be removed, and by the fault's rule one can be |

A diagnosis can be right when nothing was Verified, and it is counted as right. A Verified set with an extra setting is a correct finding, but not an exact diagnosis.

### 7.3 Reporting the result

**Verified findings.** Every cause labelled Verified counts, not only the final one, and in every kind of case, including cases that cannot be proven. All of these are published:

- the number of Verified findings
- the number of false ones
- false ones as a share of all Verified findings, or "not applicable" if there are none
- the number of cases with a false one in any of their runs
- the share of provable cases with at least one correct one, averaged over the runs of each case

**Averages and ranges**

- Each case runs three times with every version. **The case is what counts, not the run.** The three runs of a case are averaged first, because repeats of one case are not new evidence.
- Every average has a 95% range, found by drawing cases again at random 10,000 times. Cases are drawn within each of the seven kinds, eight at a time. A drawn case brings all its runs from all three versions.
- Versions are compared by the range of the **difference** between them, on the same drawn cases.
- The main comparison is the share of correct diagnoses: version 3 against version 1, and version 3 against version 2. Everything else is extra detail.
- If no false result was seen, this method gives a range from zero to zero. That does not mean false results are impossible, so the limits in section 5 are shown instead.
- Results are also shown for each kind of fault. With eight cases each, these are only examples and not firm results.

**Being open about the runs**

- Version 2 has no AI, so its three results should be the same. If they are not, the reason is found before anything is published. It may be a bug, but also a time limit or a problem with the computer. The report says which.
- For version 3, the report says how often the agent found the cause and how often the search did.
- A run that stops because of a limit or a provider failure stays in the results. A run is repeated only if the scoring program itself failed, and the report lists it.
- The model name, the date, the cost, the time, and every case and saved step are published, **even if whodiffit does not win**.

### 7.4 Cost and time

No AI call is made without a limit that the owner has already set. The order is:

1. **The owner approves a limit for a pilot.**
2. **The pilot runs once:** one development case, once with version 1 and once with version 3. It measures tokens, calls, cost and time.
3. **The owner sets two more limits,** one for the first check and one for scoring. Each covers both versions that use AI, and each has a money part and a time part.

One pilot shows what one case cost. It does not show the most that another case could cost.

| | Runs of version 3 | Example cost | Most version 3 can cost | Most versions 1 and 3 can cost together |
|---|---|---|---|---|
| First check | 14 × 3 = 42 | $15 to $36 | $84 | $168 |
| Scoring | 56 × 3 = 168 | $60 to $143 | $336 | $672 |

- The example costs use the made-up prices in INVESTIGATOR.md section 8.2. They are not measured, and real costs can be outside them.
- The highest costs use the limit of $2 for each run. Version 1 normally makes one call, so it should cost far less than its limit.
- **Time.** Only one run happens at a time. Versions 2 and 3 have 336 scoring runs. With the default limits, that is at most 201,600 requests and 336 hours. The pilot shows how far below that a normal run is.
- **Order.** All cases and versions finish their first repeat before the second one starts. If a limit is reached, the run stops and is reported as unfinished.
- The number of repeats is fixed before the scoring cases are written (section 5). It is never changed, and no case is dropped, after a scoring result has been seen.

## 8. Before a change is accepted

1. Ruff reports no problems.
2. The first five kinds of test pass on Linux and macOS, on GitHub's own machines.
3. Every ID in section 2.2 whose feature is built has a test.
4. A fixed bug has a test that failed before the fix.
5. The documents still match the code.

GitHub runs the first three on every pull request. It has no AI key.

**What tests cannot show.** They do not show how well whodiffit works on real APIs, that no secret can ever leak, or that the scoring cases are like real failures.

## 9. Decisions

**Decided by the owner.** Coding agents must not change these.

- 14 development cases and 56 scoring cases, with three repeats
- Spending limits are set after a paid pilot, and the pilot has its own limit
- No Windows support in the first release

**Still open.** Coding agents must ask the owner, not choose.

| Decision | Proposal | Needed before |
|---|---|---|
| Limit for the pilot | $4, which is $2 for each of its two runs | The first paid AI call |
| Money and time limits for the first check, and for scoring | None until the pilot is done | Each of those runs |

Requirements for building it:

- Coding agents follow the rules in section 1. A coding agent never opens a `scoring/` folder unless its task is to write or check scoring cases.
- Build order: the practice API and the engine tests come before the agent. The pilot comes before the first check. The first check with a real model comes before the web page and the full scoring.
