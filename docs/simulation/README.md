# Test engine simulator

This checks the rules in [TEST_ENGINE.md](../TEST_ENGINE.md) on made-up faults. It does not call any API or AI, and it needs only Python.

```bash
python3 engine_sim.py --part exact    > results/exact.txt
python3 engine_sim.py --part server   > results/server.txt
python3 engine_sim.py --part unstable > results/unstable.txt
python3 engine_sim.py --part compare --trials 1500 --seeds dev > results/compare_dev.txt
python3 engine_sim.py --part compare --trials 1500             > results/compare_final.txt
python3 engine_sim.py --part baseline --seeds dev > results/baseline_dev.txt
```

These are the exact commands behind the files in `results/`. Each takes under a minute on four processor cores. The same command always gives the same numbers.

Rules were chosen with the `dev` seeds, which start at 1,000,000. Published numbers use the `final` seeds, which start at 9,000,000. They were run after the rules were chosen, and no rule was changed afterwards. `baseline_dev.txt` was run last, to check the rule for the unchanged setup again. It changed no rule.

## Settings

| Setting | Value |
|---|---|
| Units | 20, or 7 for the random patterns |
| Trials per row | Shown in each row of the results |
| Repeat rules | Start 7 of 8, search lead by 2, unchanged setup lead by 3, proof lead by 3 in two rounds |
| Request limit | 600, unless the row says otherwise |
| Server change | 5 extra requests per changed setting in each condition |

## Faults

| Name | The target failure appears when |
|---|---|
| one cause | A is wrong |
| combined | A and B are both wrong |
| independent | A or B is wrong |
| hidden by another | A is wrong, unless B is wrong and C is not |
| half-changed | A is wrong. If only one of B and C is changed, a different error appears instead. |
| xor with fixed | An odd number of A, B and H are wrong. H cannot be changed. This is the first audit's counterexample. |
| cause fixed | A is wrong, and A cannot be changed |
| auto and manual, auto or manual | As combined and independent, but B is manual |
| random, never hides | Random causes of 1 to 3 units, where extra units never remove the failure |
| random, any pattern | Every in-between setup gets a random result. The whole table is drawn before the search starts, so the order of tests cannot change the fault. |

## Unstable replies

| Name | What happens |
|---|---|
| random | Each reading flips between pass and target failure with this chance. An unclear reading turns into either one. |
| unclear | Each reading becomes unclear with this chance |
| intermittent | A target failure reads as a pass with this chance |
| bursts | Each reading has this chance to *start* a run of 5 to 15 identical replies, all pass or all target failure. The share of bad readings is therefore much higher than this chance. |
| drift to 50/50 | At a random point after the starting check, every reading becomes a coin toss |

## Columns

| Column | Meaning |
|---|---|
| found% | A Verified cause was found |
| refus%, drift%, limit% | Why the case ended early: starting check, unchanged setup, or request limit. A case can count here and in found%, if it ended while making a Verified set smaller. |
| F.final | Final Verified sets that are false under the true fault |
| F.label | Cases where any Verified label given during the case is false |
| F.share% | F.final as a share of all final Verified sets |
| late | Cases with a Verified label that used readings from after the drift |
| min.cl% | Share of Verified sets where the engine says no single unit could be removed |
| min.tr% | Share of Verified sets where that is really true |
| F.min | Cases where the engine says so and it is not true |
| reads, req, p95, max | Average readings, then average, 95th percentile and highest number of requests |

In `baseline_dev.txt`, `unchanged 3` means the unchanged setup needs a lead of 3. In the `compare` files, `2x lead 3` means two rounds with a lead of 3.

## Not simulated

Time, waiting, rate limits, created items, failed undo, the AI agent, and a change in the environment that leaves both unchanged setups behaving the same.
