# Design of the local web page

This document says what each page shows, how it is laid out, and which colours and type it uses. [PRD.md](PRD.md) F8 says what the page is for, [ARCHITECTURE.md](ARCHITECTURE.md) section 14 lists its endpoints, and [SECURITY.md](SECURITY.md) sections 7 and 8 say how it is protected. If this document disagrees with one of them, that one wins.

## 1. What the page is for

A support engineer runs a case in the terminal. The page is open beside it. It answers three questions, in this order:

1. Is a cause proven?
2. Which tests show it?
3. What happened on the way?

The page only reads. It has no button that starts, approves or changes anything. Where the user must do something, the page shows the command to type.

## 2. Two rules for everything on the page

**Whose words are these?** Words of whodiffit are in the normal typeface. Everything that comes from the case, the API, a file or the AI is in the monospaced typeface. So a text in a log that says "Verified" never looks like a label.

**Colour is never the only sign.** Each label and each result is also written as a word, and each label has its own kind of border.

## 3. Pages

### List of cases, `/`

One table, the newest case first: number, name, API and endpoint, result, state, and when it started. The name leads to the case. The result is the best label among its causes, in the order Verified, Unconfirmed, Not testable, Ruled out.

If there is no case yet, the page says so and shows the command that runs one.

### One case, `/cases/{id}`

| Part | Shows |
|---|---|
| **Head** | Name, API and endpoint, state, start time. Why the case stopped, if it stopped. |
| **Causes** | One row for each suspected cause: its label, the settings in it, and the proof strip |
| **Tests** | Every test in order, while there is no report. The report has the same table. |
| **Report** | The saved report, word for word the same as `whodiffit report` |
| **Steps** | What the AI agent did, in order. Long content is closed at first. |

If there is no report, the page says why:

| State | What the page says |
|---|---|
| Running | The report is written when the case ends. If whodiffit is no longer running in the terminal, the case was cut off, and `whodiffit report {id}` writes the report. |
| Finished or stopped | The report is not saved yet. If whodiffit is still running in the terminal, it writes the report soon. If not, `whodiffit report {id}` writes it. |
| Not started | Either the case was refused, or whodiffit is waiting for the user's answer in the terminal. Both are saved as `refused`, so the page cannot tell them apart. |

### The proof strip

This is the one thing that the page shows better than the terminal. A cause is Verified only if four tests give the result that they must give. So each cause has four fields, always in the same order:

```text
Repair 1   Break 1          Repair 2   Break 2
pass       target failure   pass       target failure
```

A field with the result that is needed is filled. A field with another result is empty with a solid border. A test that did not run, did not finish or is not valid has a dashed border and says "not run", "not finished" or "not valid". The strip only repeats saved results. The label comes from the test engine and is never worked out here.

## 4. While a case is running

The page asks for new steps every two seconds, and updates the causes and the tests at the same time. New steps are added at the end. The page never scrolls by itself. When the state of the case changes, or its report is saved, the page loads again.

If whodiffit does not answer, a line at the top says that the page is no longer up to date, and the page keeps trying.

## 5. Look

The page looks like a test sheet: quiet, dense, and with one strong element, the proof strip.

| Name | Light | Dark | Used for |
|---|---|---|---|
| `ground` | `#edf1f2` | `#10191d` | Behind everything |
| `sheet` | `#ffffff` | `#18242a` | Tables and blocks |
| `ink` | `#16232b` | `#e4ecee` | Text |
| `soft` | `#4d5f69` | `#a3b4bc` | Less important text |
| `line` | `#c3ced2` | `#36474f` | Lines between rows |
| `proven` | `#0b5f63` | `#7fd0cf` | Verified, a filled field, links |
| `alarm` | `#9c3412` | `#f2a07f` | A case that stopped, a page that is not up to date |

The computer's own setting chooses between light and dark. All text has a contrast of at least 4.5 to 1.

**Type.** Only typefaces that are already on the computer, because the page loads nothing from outside: the system typeface for words, and the system's monospaced one for data. Sizes are 16 px for text, 14 px for data and tables, 20 px for headings of parts and 28 px for the name of the page. No text is smaller than 13 px.

**Layout.** One column, at most 1,080 px wide. Tables and blocks of data scroll sideways on their own, so the page itself never does. On a narrow screen, the four fields of the proof strip stand in two rows of two.

**Movement.** None.

## 6. For everyone

- The page works with a keyboard only. What is selected has a clear border.
- Each table has headings that a screen reader can use, and each page has one main heading.
- New steps are announced politely, by their short title only.
- Without JavaScript, everything is there except the updates of a running case. The page then says that it must be loaded again.
