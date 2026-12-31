# Design of the local web page

This document says what each page shows, how it is laid out, and which rules its look follows. [PRD.md](PRD.md) F8 says what the page is for, [ARCHITECTURE.md](ARCHITECTURE.md) section 14 lists its endpoints, and [SECURITY.md](SECURITY.md) sections 7 and 8 say how it is protected. If this document disagrees with one of them, that one wins.

## 1. What the page is for

A support engineer runs a case in the terminal. The page is open beside it. It answers three questions, in this order:

1. Is a cause proven?
2. Which tests show it?
3. What happened on the way?

The page only reads. It has no button that starts, approves or changes a case. Where the user must do something, the page shows the command to type.

## 2. Rules for everything on the page

- **Nothing is worked out here.** Labels come from the test engine. No sentence says that something is proven unless a saved label says so.
- **Whose words are these?** Our own sentences come from fixed code. Text from the AI always stands under "(AI)".
- **Green means proven by tests, and nothing else.** "Works" is blue and "Fails" is red.
- **Colour is never the only sign.** Every status has an icon and a word.
- **What is not saved is not shown.** A missing value says "missing". A missing fact is left out.
- Each fact stands once in a view, and one section is open at a time.

## 3. Statuses

Each case has exactly one status. It is the first one in this table that fits.

| Status | When |
|---|---|
| **Running** | The case is going on. |
| **Needs you** | A test change is not undone, or a running case waits for an answer in the terminal. |
| **Proven** | At least one cause is Verified. |
| **Not proven** | It ended with nothing Verified, or it stopped early. The list says why in a few words. |

A case that was never started is "Not proven" too. The list says "Not started", and its page says that whodiffit may still wait for an answer in the terminal.

If the program crashed, the case stays "Running" until the next `whodiffit` command, because the database cannot tell the two apart. The page says which command closes such a case.

## 4. Pages

### Cases, `/`

A list or a board, with the same cases and the same counts. Running cases come first, then those that need the user, then the newest.

- The list has a filter for the status. The board has a column for each status instead. A long column first shows five cards.
- The list shows 25, 50 or 100 cases at a time, also for one status. The buttons for the pages are there only if there are more than 25.
- The headings "Error", "Cause" and "When" have a filter. The search and the filters look through all cases. The causes are those in the list, under their status, so a reason never looks like a proven cause.
- What is chosen also stands beside the search, where a click removes it. It stays when the user changes to the board, which has no headings to choose it in.
- A window of 901 to 1,160 px has no error column, so an error cannot be chosen there. On a phone, the three filters are a row above the list.
- The address keeps the view, the filters, the search and the page, so a reload and "Back to cases" return to the same place. It only says that a cause or an error is chosen. Which one stays in the browser tab, because text of a case does not go into an address.
- If there is no case yet, the page shows the command that runs one.

### One case, `/cases/{id}`

The sections stand beside the case. One that has nothing to show is left out. The address keeps the open one, such as `#tests`.

| Section | Shows |
|---|---|
| **Result** | One sentence with the result, the label and how often it held, the proof, the suggested fix or the next step, and the test changes |
| **Differences** | Every difference: the proven first, then the tested, then the rest |
| **Causes** | Every suspected cause, its label and the reason |
| **Tests** | Every test with its setup, change, result and number of requests |
| **Steps** | What was done, with the quotes of the AI and their file and lines |
| **Setups** | Both setups, their test targets, the names of the credentials, and the two checks |
| **Similar cases** | Up to five finished cases with the same API, endpoint and failure. They are a hint, not proof. |
| **Limits and approvals** | What the case used of each limit, and what the user allowed or declined |
| **Full report** | The saved report, word for word the same as `whodiffit report` |

**The first section changes with the case.** While it runs, it is called "Progress". When the user must answer or put something back, it is called "What to do".

**The proof** is a table with both setups. It shows the result before the change, with the change, and after the change was undone.

**Copy report** copies a short form of the case as JSON. Its keys and their order never change, and a missing value is `null`. A change in the meaning of a key raises `report_version`. The ticket number is always `null`, because a case has no place for it yet.

## 5. While a case is running

The page reads the saved case every two seconds and replaces only the rows that have changed. The open section, the focus, marked text and the scroll position stay. If an answer takes longer than ten seconds, the page says that it gets none, and asks again.

- Four stages show how far the case is: Check setups, Compare, Test causes, Result. There is no percentage, because nobody knows how many causes are left.
- The headline says what happens now. The line below it says what is known. One direction that worked is never shown as a result.
- The time counts up. It stops when the case ends or when whodiffit gives no answer.
- The newest step comes first. In a finished case, the steps are in the order in which they happened.
- When the case ends, the page stops asking and shows "See the result". It does not load again by itself.

## 6. Look

All colours are tokens that begin with `--wd-`, at the top of `app.css`. There is a light and a dark palette, and the computer's own setting chooses. No template holds a colour.

- Flat and quiet: thin lines, space instead of boxes, no shadows. Only the cards of the board are boxes.
- At most one filled button on a page.
- Only typefaces that are already on the computer. The page loads nothing from outside.
- The text of a case is at most 1,080 px wide, and a sentence at most 80 characters.
- At 900 px and below, the sections become a row above the case, and each row of a table becomes a small block. The page never scrolls sideways.
- Only the sign of a running case moves, and it stands still if the computer asks for less movement. Views, filters and sections change at once. While the main page scrolls, the row or card under the mouse is not marked.

## 7. For everyone

- Everything works with a keyboard. The arrow keys, Home and End move between the sections. What is selected has a clear border.
- The first Tab on a page shows a link that skips to the content.
- Tables have headings that a screen reader can use, and each page has one main heading.
- The headline of a running case is announced when it changes. Times and counts are not.
- Text has a contrast of at least 4.5 to 1.
- Without JavaScript, the list and the first section of each case are there. The search, the filters, the pages, the board, the other sections and the updates need it.
