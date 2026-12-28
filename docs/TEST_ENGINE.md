# whodiffit: Test Engine

**Status:** Frozen. Changes need the owner's approval.

This document defines how the test engine compares setups, runs tests, searches for causes and sets labels. It covers `compare.py` and everything in `runner/`. [PRD.md](PRD.md) and [ARCHITECTURE.md](ARCHITECTURE.md) win if anything here disagrees with them.

The engine works the same with or without the AI. It must never claim more than its evidence supports.

## 1. Words used here

| Word | Meaning |
|---|---|
| **Unit** | The smallest thing that can be changed: one difference, or one confirmed group |
| **Cause** | One unit or a set of units suspected of causing the failure |
| **Condition** | One setup with one set of changes |
| **Reading** | One reply to the tested request: pass, target failure or unclear |
| **Result** | What a condition settles on after repeated readings |
| **Repair direction** | Change units in the failing setup to match the working one. The result we look for is a pass. |
| **Break direction** | Change units in the working setup to match the failing one. The result we look for is the target failure. |

## 2. Finding the differences

The engine compares settings, the request and known permissions. **Differences in the two responses are symptoms.** They are shown and can be used as evidence, but they are never tested as causes. A response value that changes on every run is not a reason to mark a setting.

- Each difference has a stable path, written as a JSON Pointer, such as `/request/headers/x-api-version`.
- A missing value, an explicit `null` and an empty string are three different values.
- Types count. The number `1`, the number `1.0`, the text `"1"` and `true` are four different values. Python's normal `==` treats some of these as equal, so the engine must compare types too.
- Header names ignore upper and lower case. Header values do not.
- Settings that change on every run, such as a timestamp in the request, are named in `case.toml`. They stay visible and can still be tested.

**Lists**

- Lists are compared in order. If the two lists have the same length, each position is compared. If not, the whole list is one difference, so one added item does not make every later item look different.
- A list marked as unordered in `case.toml`, such as token permissions, is compared by its items. "Permission `write` is missing" is then one difference. Duplicates count: `[a, a]` and `[a]` are different.

**Groups**

- A **confirmed group** comes from `case.toml` or the user. It is one unit and is never split.
- Confirmed groups that share a setting are merged into one. The user sees the merged group before the case starts.
- A **suggested group** comes from the AI. It can be tested as a set, but the search may split it. Only the user can turn it into a confirmed group.

| A group contains | The whole group is |
|---|---|
| Any setting that cannot be tested in this direction | Not testable in this direction |
| Otherwise, any manual setting | Manual |
| Only automatic settings | Automatic |

**Customer-specific values**, such as an account ID or a token, are never copied into the other customer's setup. They can be tested only if `case.toml` defines an equal change inside the same customer's setup. Otherwise they are not testable.

## 3. Sending one reading

- Each reading uses a new HTTP client for its own setup. Nothing is shared between readings or setups: no cookies, connections or sign-in state.
- The library's own retries and redirects are off.
- The reply is classified by the fixed pass and failure checks, as in ARCHITECTURE.md section 8.1.
- A timeout or connection error is an unclear reading, unless that is the target failure.
- Every attempt counts towards the request limit.

**Rate limits.** A rate-limit reply is not a reading, unless that is the target failure. The engine waits as long as the API asks, then tries again, at most three times per condition. If the wait does not fit in the time left, without touching the undo reserve, the engine does not wait. It undoes any change and stops the case.

**If the tested request changes data**

- A timeout, an error or a rate-limit reply does not prove that nothing happened. The engine looks for the created item by its marker and settles it, as in ARCHITECTURE.md section 7, before sending anything else.
- Each created item is removed and confirmed gone before the next reading. Otherwise an old item could change the next reply.

**If the environment is disposable**, safe leftovers are not enough. Every reading must also start from the same conditions. `case.toml` must describe either a reset step or how each reading avoids earlier leftovers, such as a new unique name. If it does neither, the case is refused.

**Waiting for a change to take effect.** Some changes take time to spread. Every server or manual change must state a waiting time, which can be zero. The engine waits after making the change and again after undoing it.

## 4. Repeat rules

These are fixed when the case starts and saved in `rules_json`. Nothing changes them during the case.

| Where | Rule | Most readings |
|---|---|---|
| **Starting check** | At least 7 of 8 readings per setup must be as expected | 8 |
| **Search test** | Repeat until one kind of reading leads each other kind by 2 | 9 |
| **Unchanged setup, before and after** | Lead by 3, and it must be the expected result | 9 |
| **Repair or break test** | Lead by 3 | 9 |
| **Verified** | Two separate rounds must agree, as below | |

If nothing leads by enough, the result is unclear. An unclear reading counts as its own kind. It is never counted as a pass or a target failure.

**Two rounds**

1. **Round 1** runs one repair test and one break test.
2. If both give the hoped result, **round 2** runs both again from the start: check the unchanged setup, make the change, test, undo it, and check again.
3. The cause is Verified only if both rounds agree. If they disagree, it is Unconfirmed.

Round 2 can only stop a cause from being Verified. It never gives a failed cause a second chance. The order is repair, break, repair, break, so the two tests of the same kind are apart in time. A short burst of bad replies is then unlikely to fool both.

For a manual change, the user has to make and undo it again in round 2. As the PRD says, one approval covers one test. A change that needs approval therefore needs it again in round 2. If the user declines, or round 2 cannot finish, the cause is Unconfirmed.

**How often would one result be wrong?** This table assumes that each reading is independent, and is either right or the exact opposite.

| Chance one reading misleads | Lead by 2 | Lead by 3 | Starting check accepts one setup |
|---|---|---|---|
| 1% | 0.01% | under 0.001% | 99.7% |
| 5% | 0.28% | 0.015% | 94% |
| 10% | 1.2% | 0.14% | 81% |
| 20% | 5.8% | 1.5% | 50% |
| 50% | 47% | 34% | 4% |

The table does not cover unclear readings, bursts of bad replies, or the effect of testing many causes in one case. Section 8 shows what happens when some of these are simulated.

**Why two rounds.** The simulation compared one round with a lead of 4 against two rounds with a lead of 3. Two rounds cost about 12 more requests per case. They removed almost all false Verified labels caused by bursts, while a longer single round made bursts worse. The price is that fewer cases with unstable replies end Verified. A stricter check of the unchanged setup, 7 of 8, was also tried. With 5% of readings misleading, it wrongly stopped 55% of cases, against under 1% for a lead of 3, so it was not chosen.

## 5. Running one repair or break test

1. Check that every unit in the cause can be changed in this direction. If not, stop: this direction is not testable.
2. Hold back the undo reserve (section 9). If it does not fit, do not start.
3. Check the unchanged setup.
4. Make the changes, confirm them, and wait.
5. Take readings until the result settles.
6. Undo the changes, confirm, and wait. Server settings come first, then manual changes. A set with a manual change is checked once more as a whole (ARCHITECTURE.md section 7).
7. Check the unchanged setup again.

The test is **valid** if steps 3, 4, 6 and 7 went as planned, whatever step 5 showed. If it is not valid, its evidence is thrown out and the cause stays Unconfirmed. A cause that has its label is not tested again in this case, so nobody can keep trying until they like the answer.

**If the unchanged setup does not give its expected result, the case stops.** The test environment may have changed, so evidence from before and after must never be combined.

- The current test is not valid, and search results are thrown out.
- A cause with only one finished direction stays Unconfirmed.
- Labels that were already complete are kept, with the conditions they were tested under. The report also says that the case stopped because of drift.
- Continuing needs a new case.

These checks cannot notice a change in the environment that leaves both unchanged setups behaving the same.

## 6. Setting the label

`proof.py` uses only this table and the rules below it. If round 2 never began, the label comes from round 1.

| Repair test | Break test | Label | What the evidence supports |
|---|---|---|---|
| Pass, in both rounds | Target failure, in both rounds | **Verified** | This change repairs the failing setup and breaks the working one, under the conditions tested |
| Target failure | Pass | **Ruled out** | This exact change did not affect the target failure in either direction |
| Pass | Pass | **Unconfirmed** | It repairs the failing setup. It does not break the working one. |
| Target failure | Target failure | **Unconfirmed** | It breaks the working setup. It does not repair the failing one. |
| Not testable | Not testable | **Not testable** | Neither test was possible, and why |
| Any other combination | | **Unconfirmed** | Which part is missing, unclear or not valid, or that round 2 did not confirm round 1 |

- **Not testable** means the change is impossible or not allowed. **Not run** means the case stopped or reached a limit first. A cause that was not run is Unconfirmed, never Not testable.
- **An unclear result is never evidence against a cause.** It can only lead to Unconfirmed.
- An Unconfirmed label does not claim that another cause exists. The report may suggest it as a possibility, marked as not tested.
- Ruled out covers only the exact set tested. A unit ruled out alone can still be part of a larger cause.
- Each cause gets round 1 once, and round 2 only if round 1 fully worked.

**Round 2 can only confirm.** Once round 2 has begun, the cause is either Verified or Unconfirmed. A result that disagrees, a test that is not valid, an interruption, a declined approval or an unfinished test all give Unconfirmed. Round 2 alone can never make a cause Ruled out.

**Unclear is not the same as unfinished.** A finished test can have the result unclear. An unfinished test has no result. The label reason says which one happened.

**Every proof can be checked from saved rows**

- Each repair and break test saves its round number, 1 or 2, in a `round` field in the `tests` table. This is one more field beside the main ones listed in ARCHITECTURE.md.
- A Verified cause must have all four finished and valid tests: repair and break in round 1, and repair and break in round 2. Each is found through its cause, kind and round.
- `repair_test_id` and `break_test_id` point to the round 2 tests.

## 7. Searching without AI

The search finds a set of units worth proving. It never sets a label itself. A search test follows section 5 without the checks before and after (steps 3 and 7).

**Every condition starts from the unchanged setup.** "Adding" units to a set means building a new, larger set and testing it from the start. The engine never leaves a change in place between conditions.

**Order.** Units named in the failing reply or the logs come first, then the rest by path. In AI mode, the agent can give its own order. The order affects the number of tests, and which valid set is found first.

### 7.1 The method: ddmin

The search uses delta debugging (ddmin) on the automatic units. It first changes all of them together. If that gives the result it is looking for, it splits them into parts, keeps any part or remainder that still gives that result, and repeats with smaller parts.

- **Break search:** look for a small set that makes the working setup show the target failure.
- **Repair search:** look for a small set that makes the failing setup pass.

An unclear result is not a hit, so a half-changed setup with a different error cannot mislead the search.

QuickXplain can be faster, but it assumes that extra differences never hide the failure. It is not in the first release.

### 7.2 The full procedure

Stop as soon as a cause is Verified, then go to section 7.3.

1. **Suspected cause.** If there is one, test it both ways.
2. **Grow it.** If only one direction worked, search the other automatic units in the direction that did not work, always together with the original units. Then test the larger set both ways.
3. **Break search.** Test what it finds both ways, and grow it if needed.
4. **Repair search.** Do the same.
5. **Causes with manual units.** Test each manual unit alone. Then test it together with each automatic set that worked in one direction. Test at most six such sets per case. The user approves each one and can decline.
6. **Small sets.** Test every single automatic unit, then pairs in order of priority, then sets of three among the first six units. For each set, do a break search test. If it works, do a repair search test. If both work, test the set fully.
7. **Nothing Verified.** Report the cause as not proven, with what was learned.

Step 6 matters when settings hide each other, because changing everything together can then hide the cause. A search test starts only if the requests left would still cover a full proof of a set of up to two units. This is an estimate, so a larger set can still reach the limit.

**The report must list what was not explored:** units that could not be tested, manual sets the user declined, single units and pairs not reached, and the fact that larger combinations were not all tried.

A cause that already has a label is not tested again. A search result is reused only within the same case, for the same setup and the same set of changes. Repair and break tests never reuse search results.

| Fault | Break search finds | What growing adds | Verified set |
|---|---|---|---|
| Only A matters | A | Nothing | A |
| Fails only when A and B are both wrong | A and B | Nothing | A and B |
| Fails when either P or Q is wrong | P | Q, because P alone does not repair it | P and Q |

### 7.3 Making a Verified set smaller

If a Verified set has more than one unit:

1. Leave out one unit and test the smaller set both ways.
2. If the smaller set is Verified, it becomes the current set. Start again from step 1 with it.
3. If not, put the unit back and try the next one.
4. Stop when every unit of the current set has been tried, or a limit is reached.

Two units are never removed together because each could be removed alone. Only a set that was itself tested can be reported.

| Leaving out one unit gave | What is known |
|---|---|
| A valid opposite result in at least one direction, with no disagreement between rounds | The smaller set was rejected |
| Anything else that is not Verified | Not known |

An opposite result is a target failure in the repair test, or a pass in the break test.

| What the report may say | When |
|---|---|
| **Verified set** | It passed both tests in both rounds |
| **No single unit could be removed in these tests** | Every smaller set was rejected |
| **Verified, may not be minimal** | At least one smaller set is not known |

The report describes what happened, not what is needed. These tests usually rest on one round, so they are weaker evidence than Verified.

- **Write:** "Without permission P in the change set, the target failure did not appear in this test."
- **Do not write:** "Permission P is needed to cause the failure."

The larger Verified set stays in the report too.

## 8. What this method can and cannot promise

**What ddmin gives.** When ddmin finishes, no single remaining unit could be removed and still give a hit in the recorded search results. That is a fact about the search, not proof that each unit is needed. An unclear result, a misleading reading or a limit can all leave extra units in. Only section 7.3 supports a statement about leaving a unit out.

**When a Verified set is certain to be found.** All of these must be true:

1. Changing all automatic units together makes the working setup show the target failure, and makes the failing setup pass.
2. Once a set of changes causes the target failure, adding more units never removes it.
3. Every reading is right.
4. There are enough requests and time for the searches to finish.
5. The test environment stays the same, and every change is allowed, takes effect and can be undone.

The reason is short. By 1, the break search finds a set C that causes the failure. By 1 again, growing C finds a larger set that also repairs the failing setup. By 2, that larger set still causes the failure. So it passes both tests. In simulation, all 4,000 random faults that met these conditions ended Verified. Right readings alone are not enough: condition 5 must hold too.

The engine can check condition 1 by testing, but not condition 2. If the cause is something the engine cannot see or change, such as a hidden flag at the API provider, condition 1 fails and nothing may be found.

**What it cannot promise**

- That it finds a cause outside those conditions. Interactions, changes that are not available and limits can all prevent it.
- That a set is the smallest possible, or the only one.
- That a Verified label is never wrong when replies mislead. Zero false Verified results is the target, not a guarantee.

**Cost.** For *n* units, one ddmin search needs about 2 × log₂ *n* conditions at best, and *n*² + 3*n* at worst. For 20 units the worst case is 460 conditions before any repeats. The limits in section 9 stop long before that, so they also limit what can be found.

### Simulation results

These rules were run on made-up faults with 20 units. No real API or AI was used. A Verified set counts as **false** if, under the true fault, it does not both repair the failing setup and break the working one.

Rules were chosen on one set of random seeds. The numbers below come from a separate set that was not used for choosing.

**Every reading right, changes only in the request**

| Fault | Verified | Average requests | Most requests |
|---|---|---|---|
| One cause | 100% | 67 | 74 |
| One cause, correct first guess | 100% | 52 | 52 |
| One cause, wrong first guess | 100% | 85 | 92 |
| Two causes needed together | 100% | 133 | 150 |
| Two independent causes | 100% | 119 | 130 |
| One setting hiding another | 100% | 70 | 108 |
| Broken in-between setups | 100% | 74 | 108 |
| Hidden by a setting that cannot be changed | 100% | 71 | 94 |
| One automatic and one manual cause, needed together | 100% | 105 | 112 |
| Cause cannot be changed | 0%, always reported as not proven | 440 | 440 |

**Changes on the test server.** Each changed setting costs 5 more requests per condition: read, change, confirm, undo and confirm. This shows how often a Verified cause was found within the limit.

| Server settings among the 20 | Fault | Limit 300 | Limit 600 | Limit 1,000 |
|---|---|---|---|---|
| 5 | One cause | 100% | 100% | 100% |
| 5 | Two causes needed together | 39% | 100% | 100% |
| 10 | One cause | 86% | 100% | 100% |
| 10 | Two causes needed together | 7% | 89% | 100% |
| 20 | One cause | 0% | 100% | 100% |
| 20 | Two causes needed together | 0% | 21% | 94% |

**Unstable replies**, 20,000 runs for each of five faults, limit 600

| Kind of instability | Refused at the start | Verified | False Verified |
|---|---|---|---|
| 5% of readings misleading, at random | 12% | 88% | 0 of about 88,000 |
| 10% misleading, at random | 35% | 59 to 62% | 0 of about 60,900 |
| 10% unclear, at random | 35% | 59 to 62% | 0 of about 61,100 |
| Failure appears only 80% of the time | 50% | 27 to 37% | 1 of about 34,100 |
| Failure appears only half the time | 97% | Almost none | Too few to measure |
| Bursts of 5 to 15 identical wrong replies | 19% | 27 to 43% | 0 of about 37,700 |

- The cost of safety is coverage. With unstable replies, many cases that have a real answer end as not proven or are stopped.
- **Claims about removing units are less reliable.** In the burst test, up to 7% of "no single unit could be removed" claims were wrong. With 10% random errors it was about 0.3%.
- When the environment turned random partway through a case, 408 of 100,000 cases (0.4%) still ended Verified using some readings from after the change. The causes were right, but part of that evidence was luck. No fixed number of checks can rule this out. This is why every label says "under the conditions tested".
- Zero false results in a simulation does not mean zero in real use. Real APIs can fail in ways these faults do not copy.

The simulator, its settings and the full results are in [simulation/](simulation/).

## 9. Limits

The agent's step and spending limits are set in INVESTIGATOR.md. The engine uses these two.

| Limit | Default |
|---|---|
| Request attempts per case | 600 |
| Total time per case | 60 minutes |

The user can change them in `case.toml` before the case starts. A limit can stop the search before it finds a cause that exists, and the report says so when that happens.

**Low limit warning.** `whodiffit check` warns the user when the request limit is below 250 plus 40 for each setting that is changed on the server. This rough rule comes from the simulation with 20 units. With the default limit, the warning appears from 9 server settings.

**Undo reserve.** The reserve is worked out from the change definitions in `case.toml`, before the test starts. Each definition must state its waiting time, its request timeout and the most checks it needs.

| For every | Requests held back | Time held back |
|---|---|---|
| Setting in the set | 1 undo, plus its confirming checks and any operation-status checks | The timeouts of those requests, plus the waiting time |
| Setting in a set of two or more with a manual change | Its confirming checks once more | The timeouts of those requests, plus the waiting time |
| Item the tested request may leave behind | 1 cleanup, plus its confirming checks | The timeouts of those requests |

- If the reserve cannot be worked out or does not fit, the test does not start.
- An undo that needs several different requests is not automatic. It must be defined as separate linked changes, or be manual.
- If undoing fails or runs out of reserve, the change becomes `not_restored` and the target is blocked.

**Restore checks.** The `restore` command may send the confirming and status checks from the change definition once for each unresolved change. The user approves this each time.

## 10. Settling an unknown change

ARCHITECTURE.md section 7 lists what can settle an unknown change. When the user confirms it from the provider or an audit log, the confirmation must identify that exact operation. It is saved with:

- the change it refers to
- the target and setting
- the time the request was sent
- the provider's own operation or log ID, if there is one
- where the confirmation came from

A general statement such as "the system looks fine now" is not accepted.

## 11. What the tests must cover

TESTING.md must include a test for each of these.

| Situation | Required behaviour |
|---|---|
| One cause | The correct set is Verified |
| Combined causes | The set is Verified, with no claim about one unit alone |
| Independent causes | What causes the failure and what repairs it are reported separately |
| Hidden cause, outside the first six units | Found when the limit allows |
| Every listed unit can be changed, but the real cause is not listed | Not proven |
| Only the repair works, or only the break works | Unconfirmed |
| A different error replaces the target failure | Unclear |
| The unchanged setup drifts between the two tests | The case stops and the evidence is not combined |
| Round 1 works but round 2 does not | Unconfirmed, never Ruled out |
| Round 2 is interrupted or not valid | Unconfirmed |
| A test finishes unclear, and another does not finish | The label reasons are different |
| A Verified label is worked out again from saved rows | All four tests are found by cause, kind and round |
| The user declines round 2 | Unconfirmed |
| The case stops after a cause is Verified | The label is kept, and the report also says why the case stopped |
| Leaving a unit out gives an unclear result | No claim that the set is minimal |
| Two units can each be removed alone | They are not removed together without a test |
| The undo reserve does not fit | The test is refused before any change |
| A rate-limit wait is longer than the time left | The case stops without using the reserve |
| Confirmed groups overlap | They are merged the same way every time |
| A limit is reached during a test | Changes are undone and nothing is Verified from it |
| `true` and `1`, an item added to a list, duplicates, header name case, and missing or `null` | Compared as in section 2 |

## 12. Decided, and still to do

The owner approved these defaults: the repeat rules in section 4, 600 requests and 60 minutes. Tests on real APIs may be a reason to look at them again. Coding agents must not change them.

Requirements for later documents:

- SECURITY.md: names for hidden values must never match text that appears in a real response.
- TESTING.md: a blocked target must stay blocked whichever database file is used, or scoring must run on targets that normal cases can never use.
