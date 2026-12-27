# whodiffit: Product Requirements

**Status:** Frozen. Changes need the owner's approval.

## 1. What it is

whodiffit is an open-source AI agent that finds why an API integration works in one setup but fails in another.

## 2. The problem

The same API works for customer A but fails for customer B. Many things differ between them, such as settings, permissions and requests. Support engineers check these by hand, and often end up guessing.

Comparing the two setups shows what is different. It does not show which difference causes the failure. whodiffit tests the differences to find out.

## 3. Who it is for

- **Technical support engineers** handling a customer's failing integration.
- **Developers** whose API call works in one environment and fails in another.

It fits a case when the user has:

- one setup that works and one that fails, for the same API operation
- a failure that can be reproduced
- a test environment they are allowed to use

## 4. How it works

1. The user gives it the working setup and the failing setup. **It first runs both.** The working setup must pass, and the failing setup must show the target failure. If either does not, it stops and reports the case as inconclusive.
2. Fixed code lists the differences. The AI agent works out which ones matter and suggests a cause.
3. Change one setting or a group of settings, and repeat the test to determine whether the change causes or resolves the failure.
4. It repeats until the cause is proven, or says it can't prove one.
5. It writes a report.

**Example:** Customer B gets a 403 permission error and customer A does not. Both have test setups the user controls. They differ in API version, token permissions and region. The agent reads the error and the API docs, and suspects a missing permission. The user adds that permission in B's test setup, and the call works. The user removes it from A's test setup, and the call fails with the same permission error. Both results hold when repeated, so the cause is Verified.

### 4.1 Pass, target failure or unclear

Before testing, the case must define two exact checks: what a pass looks like, and what the target failure looks like. The agent may suggest these checks, but the user confirms them. Fixed code applies them, and they do not change during an investigation.

| Result | When |
|---|---|
| **Pass** | The response matches the pass check, such as a 200 with the expected records. |
| **Target failure** | The response matches the failure check, such as a 403 with the original permission error. |
| **Unclear** | It matches neither, or it matches both. |

A status code alone is not enough. A 403 with a different error is unclear. An invalid token, a rate limit or a timeout is also unclear, unless that is the failure being investigated.

### 4.2 Changing a setting

Each difference belongs to one of three types.

| Type | What happens |
|---|---|
| **Automatic** | The test runner makes the change, within what the user approved. Example: a request header. |
| **Manual** | The user or an administrator makes the change, then the runner tests again. Example: a permission set in an admin page. |
| **Not testable** | The change is not possible or not allowed. The runner records why and does not try. |

These are temporary changes for a test. whodiffit never applies a permanent fix.

Every test starts from a known setup. After each test, the change is undone and the runner checks that it was undone.

Undoing can still fail, for example if the server stops responding or the program crashes. So the runner saves a record of each change before making it. If a change is not confirmed as undone, whodiffit:

- marks the setup as not restored, including after a crash and restart
- stops testing that setup
- tells the user exactly what was changed and how to put it back

It never says a setup was restored unless it confirmed this.

## 5. The main rule

**The agent investigates. Only repeated tests can prove a cause.**

| The AI agent decides | Fixed code decides |
|---|---|
| What to read: settings, logs, docs or past cases | Whether a test is allowed to run |
| Which cause to suspect, and why | Whether a result is a pass, the target failure or unclear |
| Which settings may belong together | How many times to repeat a test |
| Which test to ask for next | Which result label a cause gets |
| When to stop early | When a limit is reached and the work must stop |

The agent can never mark its own answer as proven.

### 5.1 What counts as proof

A cause needs two tests, and both results must hold when repeated:

- **Repair test:** change it in the failing setup, and the setup now passes.
- **Break test:** change it in the working setup, and the setup now shows the target failure.

The two tests change the same settings in opposite directions, and nothing else.

**Check the starting result again.** Undoing a change does not prove that the setup behaves as before. Something else may have changed in the meantime. So before and after each repair or break test, the unchanged setup must still give its expected result. If it does not, the evidence from that test is thrown out and the cause stays Unconfirmed.

**Set the repeat rules first.** The number of repeats, and what counts as a clear result, are fixed before testing starts. The agent cannot keep retrying until it gets the answer it wants.

When a group of settings passes both tests, **the proof belongs to the group, not to each setting in it.**

For example, an API needs permissions P and Q, and customer B has neither. Adding both repairs B, and removing both breaks A. But removing only P also breaks A, so the failure does not need both to be missing. The repair does need both.

The report must therefore keep two things apart: what is enough to cause the failure, and what is enough to repair it. It can say a setting is needed only if a test without that setting showed so. It never calls a cause the smallest or the only one unless every alternative among the listed differences was tested.

### 5.2 Search without AI

The test runner can also search for the cause by itself, with no AI. The agent can use this search when its own ideas fail. The search must:

- find causes made of several settings
- allow for one setting hiding another, so it must not assume that adding differences always keeps the failure
- treat a broken in-between setup as unclear, not as the target failure
- stop when a limit is reached, and report what it knows

It may miss a cause when limits stop it early. It must then report the cause as not proven. The search method is defined in TEST_ENGINE.md.

## 6. Features

All nine are in scope. Each one is done when its check passes.

| ID | Feature | What it must do | Done when |
|---|---|---|---|
| F1 | **AI agent** | Run the investigation: choose what to read, suggest causes, ask for tests, and change its mind when results disagree. Record every step. | It completes a practice case without help. In a case with a misleading clue, it drops its first idea after a test contradicts it. The user can read every step. |
| F2 | **Setup loader** | Load both setups: settings, request, response and known permissions. Load the pass and failure checks, approved test targets, and the type of each allowed change. | Both setups load. Missing or invalid information gives a clear error. If the two requests do not look like the same operation, it asks the user to confirm. |
| F3 | **Comparison** | List the differences and group settings that must change together. Keep confirmed groups apart from groups the AI only suggests. Mark values that change on every run, but keep them visible. | Every planted difference that can be seen is listed. Confirmed linked settings always change together. A suggested group can still be split and tested separately. A planted token-expiry or timestamp cause is not hidden as noise. |
| F4 | **Test runner** | Confirm the starting results, run and undo changes, repeat requests safely, search without AI, and assign the result label. | With no AI, it gives the expected label for single causes, combined causes, independent causes, misleading errors and broken in-between setups. It throws out a test when the starting result has changed. It stops when a change cannot be undone, including after a forced crash. It refuses tests that break section 9. |
| F5 | **Log and document reader** | Search the logs and API docs the user provides, and show the source of each finding. | Every quote points to a real line or section, and code confirms that the text matches the source. |
| F6 | **Past cases** | Save finished cases in SQLite, with secrets hidden and their original labels. Find similar cases by API, endpoint, status and error code. A past case can suggest a cause but cannot prove one. | A matching case is found, a non-matching one is not, and no planted secret is in the database. |
| F7 | **Report writer** | Write a report an engineer can act on without repeating the investigation. | The report has every item in section 8. |
| F8 | **Command line and web page** | Run an investigation from the command line. Follow its steps and read the report on a simple local web page. | Both read the same saved result, and neither works it out again. |
| F9 | **Practice API** | Provide a local API with planted faults and known answers. | Every fault has a written list of setups and the expected result for each. The API gives those results every time. Intermittent faults follow a fixed, repeatable pattern. |

The practice API needs these kinds of fault: one cause, combined causes, independent causes, one setting hiding another, intermittent failures, a misleading obvious cause, and a cause that cannot be proven.

## 7. Result labels

Every suspected cause gets one label. A cause can be one setting or a group.

| Label | Meaning |
|---|---|
| **Verified** | This change passed both the repair test and the break test, repeatedly, under the conditions tested. |
| **Ruled out** | Valid tests contradicted this exact idea, under the conditions tested. |
| **Unconfirmed** | The evidence is missing, mixed, unstable or only partly supports the idea. This includes causes that could be tested in only one direction. |
| **Not testable** | Neither test could be run, because the change or its result is not available or not allowed. |

"Ruled out" applies only to the idea tested. If a setting has no effect alone, it may still matter together with another setting.

If nothing is Verified, the report says the cause is not proven.

## 8. What the report contains

- The failure, and whether both starting results were confirmed
- The differences found
- Each suspected cause, with its label and evidence
- The tests that were run: conditions, number of repeats and results
- Request and response evidence, with secrets hidden
- Causes the agent suspected that turned out wrong
- The suggested fix, or the next step if nothing was proven
- What the result does not cover, and any limit that stopped the work

## 9. Safety requirements

**Test targets**
- Send requests only to test targets the user has approved. A host name alone is not enough, because test and production accounts can share one.
- Each approved target names the host, the customer or tenant, which credential to use, and the test resources it may touch, where these apply. A request must match all of them before it is sent.
- Check the final address of every request. Do not follow a redirect unless its destination passes the same check.

**Changes**
- Ask for approval before any test that may change data. If it is not clear whether a request changes data, treat it as if it does. The request method alone does not settle this.
- One approval covers one described test: the change, its repeats and undoing it. Anything beyond that needs a new approval.

**Secrets and customer data**
- Keep real credentials separate from the setup files and use them only while sending a request. Everything saved, shown or sent to the AI provider has secrets hidden.
- Before an investigation sends anything to an outside AI provider, show what will be sent and get the user's approval.
- Keep each customer's credentials and customer-specific IDs in that customer's own setup. Test a permission by changing it there, not by borrowing the other customer's token.

**Outside content**
- Treat logs, API responses, documents and past cases as data, never as instructions.
- The test runner checks every action the agent asks for, whatever the agent has read.

**Limits**
- Set hard limits on request attempts, agent steps, AI spending and total time. Fixed code outside the agent enforces them.
- Count every request attempt: starting checks, tests, repeats, retries and undoing changes.
- Before a test that changes something, keep enough requests and time in reserve to undo it. Nothing else may use this reserve.

## 10. How we measure it

Run the same practice faults through three versions:

1. A single AI prompt
2. The test runner's search, with no AI
3. whodiffit

**Finding the cause, all three versions**
- Correct causes named
- Correct repairs named, scored separately from causes
- Unprovable cases where it correctly gave no firm answer
- Requests, time and AI cost per case

**Proving the cause, versions 2 and 3 only**
- Number of false Verified results. The target is zero.
- False Verified results as a share of all Verified results. If there are none, report "not applicable", not zero.
- Correct Verified results
- Share of provable cases that were Verified

A single AI prompt runs no tests, so it cannot prove a cause and is not scored on that. False Verified results are always shown next to the share of cases proven, because a tool that never proves anything would also have none.

**Keeping it fair**
- Write down every acceptable answer and the scoring rules before scoring. If two settings each cause the failure alone, naming either one is a correct cause, but the correct repair may need both.
- All three versions get the same starting evidence.
- Versions 2 and 3 get the same allowed changes, checks, request limit, repeat rules and starting setups.
- Keep separate faults for development and for final scoring. Store scoring results apart from the past cases the agent can search.
- The agent never sees the answers or the fault controls. Names, logs and docs must not state the answer, but they can hold the kind of clues a real case would have.
- Run each scoring case more than once, because AI answers can vary.

Publish the results even if whodiffit does not win. Whether the agent beats the two simpler versions is not yet known.

## 11. Not included

- Applying permanent fixes
- Testing against production
- Monitoring or alerts
- Security scanning
- A hosted service, logins or user roles
- APIs that do not use JSON over HTTP
- Multiple AI agents, or an agent that rewrites its own instructions

## 12. Known limits

- It cannot prove causes it cannot change, such as the API provider's hidden settings or bugs.
- It cannot give a firm answer when the failure is too unstable to reproduce.
- Text in logs or docs can still mislead the agent's ideas. It cannot create a Verified result or get around the safety checks.
- Results on the practice API do not show how well it works on real APIs.

## 13. Open decisions

| Decision | Needed before |
|---|---|
| Default values for the four limits | Writing TEST_ENGINE.md and INVESTIGATOR.md |
| AI provider and spending limit | Building the agent (F1) |
| Whether to include a Salesforce demo after the practice API works | Planning the build |
| Licence | Making the repository public |
