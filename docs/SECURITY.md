# whodiffit: Security

**Status:** Frozen. Changes need the owner's approval.

This document defines how whodiffit keeps requests on approved targets, protects secrets, and handles text it cannot trust. It covers `runner/guard.py`, `runner/http.py`, `runner/changes.py`, `redact.py`, `case.py`, `cli.py`, `db.py` and `web/`. [PRD.md](PRD.md), [ARCHITECTURE.md](ARCHITECTURE.md), [TEST_ENGINE.md](TEST_ENGINE.md) and [INVESTIGATOR.md](INVESTIGATOR.md) win if anything here disagrees with them.

## 1. What can go wrong

| Risk | Main protection | Section |
|---|---|---|
| A request reaches production or the wrong customer | Every finished request must match an approved template, and connect to an allowed address | 2 |
| A case folder from someone else sends your token to their server | You approve each address and credential before the credential is read, and the full plan before the first request | 3 |
| A change happens that you did not agree to | One approval covers one exact test | 3 |
| A secret reaches the AI provider, the database, the screen or a report | Secrets are hidden in one place, and checked again before anything leaves | 4 |
| Something fails while a setting is changed | Tests stop. The change is undone if that is safe, and the target stays blocked until this is confirmed. | 5 |
| Text in a log or API reply gives the agent instructions | The agent has no power to act on them | 7 |
| Text in a log or API reply attacks your terminal, browser or report | It is made harmless before it is shown | 7 |
| Another website reads your local web page | The page answers only to its own address | 8 |

**What we trust:** the user, their computer, and the installed program. **What we do not trust:** the AI model, API replies, logs, documents, past cases, and case folders made by someone else.

**What we cannot protect against:** another program on the same computer that runs as the same user. It can already read the same files and environment variables.

## 2. Checking every request

**The main rule: a request is sent only if it matches an approved template exactly.** Code cannot know what every field of every API means. So it does not try to judge an unknown field. Anything that is not in the template is refused.

### 2.1 Targets and request templates

Each **target** in `case.toml` belongs to one setup and names:

| Item | Example |
|---|---|
| Scheme, host and port | `https://api.example.com`, port 443 |
| Network | `public`, or the exact private addresses it may use |
| Customer or tenant | The ID that the API itself uses, or `credential only` if the request does not contain one |
| Credential name, and the one place it goes | `CUSTOMER_A_TOKEN`, in the `Authorization` header |
| Test resources it may touch | order `test-001` |

Each **request template** belongs to one target. There is one for the tested request, taken from `working.json` or `failing.json`, and one for each request in an allowed change, check, undo or cleanup. It fixes every part:

| Part | What the template fixes |
|---|---|
| Method and path | Exact, apart from marked slots |
| Query | Every name and value, with repeats and their order |
| Headers | Every name and value. The few that the HTTP library adds are on a fixed list. |
| Body | The whole JSON. A name that appears twice in one object is refused. |

**Only a marked slot can change.** There are five kinds:

| Slot | What may go in it |
|---|---|
| Customer | This target's customer only |
| Resource | A listed test resource |
| Credential | This target's credential only |
| Setting | One of the two values from the comparison, if an allowed change covers it. One of them can be "missing". |
| Generated value | A value made by a stated rule, such as `whodiffit-` and 12 random letters |

The user marks which fields name a customer or a resource. `whodiffit check` shows each full template with its slots and secrets hidden, and the target approval (section 3) shows it again. If a field is marked wrongly, the user can see it there.

**IDs that the API creates.** To clean up a created item, the engine may need an ID from a reply. The ID cannot be used until a check request that changes nothing has found the item. `case.toml` says where in that reply to find each of these, and all must match:

- the marker chosen before sending (ARCHITECTURE.md section 6.2)
- the type of item
- the customer
- the ID itself

If the API does not show the customer, the check request must contain it, or use this target's credential. If any of this cannot be shown, the case is refused before the first request. The ID may contain only letters, digits, `-` and `_`, and goes only into that item's cleanup and check requests.

### 2.2 Checking the finished request

The guard runs inside the part that sends the request. This is the last step before the network, so nothing can change the request after it. Checking the text of an address earlier is not enough. For example, HTTPX2 sends `https://good.test\@evil.test/` to `evil.test`.

All of these must pass, in this order. If one fails, nothing is sent.

1. **Address.** Scheme, host and port are exactly those of the target. The host is compared in its plain ASCII form, so a lookalike letter from another alphabet does not match. The `Host` header is the same host.
2. **No tricks.** No user name in the address, and no `..`, encoded dots, encoded slashes or backslashes in the path.
3. **Template.** The guard builds the expected request from the approved template and slot values, and compares every part. Anything extra, missing or different is refused.
4. **Other customer.** No credential or listed ID of the other customer is anywhere in it. A value that both setups list as their own is allowed.
5. **Approval and limits.** Any approval it needs exists and matches, and the attempt has been reserved.

### 2.3 Checking where it connects

A correct host name can still lead to a wrong machine. So the network address is checked too, at the moment of connecting:

1. Look up the addresses of the approved host.
2. **Every** address must be allowed. If one is not, there is no connection.
3. Connect to one of those same addresses, without looking the name up again.
4. The server's certificate must be valid for the approved host name.

| Address | Allowed? |
|---|---|
| Public | Yes, if the target says `public` |
| Private, shared, reserved for documentation, or this computer | Only the exact addresses the target lists and the user approved |
| Link-local, which includes cloud machines' internal settings pages | Never |
| Unspecified (`0.0.0.0`, `::`), multicast, broadcast and reserved for future use | Never |

Some IPv6 addresses carry an IPv4 address inside, such as `::ffff:10.0.0.6` or `64:ff9b::a9fe:a9fe`. The inner address is taken out first and then checked. This matters, because Python's own check calls the second one public, while it leads to a cloud settings page.

A target with private addresses connects only to those. It does not also allow public ones.

We built a small version of this with HTTPX2. It connected to the approved address and refused each wrong address, wrong certificate and changed `Host` header before the server received a request.

### 2.4 How requests are sent

`http.py` uses these settings for every client. Some of them change what HTTPX2 does by default.

| Setting | Why |
|---|---|
| Redirects off | A redirect could lead anywhere |
| `trust_env=False` | Otherwise a proxy named in an environment variable receives the request and its credential |
| No sign-in helpers or hooks from the library | They can change a request or send another one |
| A new client for every reading | A client keeps cookies and sends them again |
| HTTPS only, with certificates always checked | Stops another server from pretending to be the target. Plain HTTP is allowed only to this computer, for the practice API. |
| Limits on size and time while the reply arrives | See section 7 |

**Private certificates.** If a test server uses its own certificate, `case.toml` can name the file. A case folder must not be able to add trust by itself, so the access approval (section 3) shows the certificate's owner, end date and SHA-256 fingerprint. The approved copy is kept in memory and is used for that target only. Certificate checking can never be switched off.

**The AI provider.** Its address is fixed in `provider.py`. The same rules on environment settings, redirects, certificates and public addresses apply. No private certificate can be used for it.

Proxies are not supported in the first release.

## 3. What the user approves

| Approval | When | What it covers |
|---|---|---|
| **Access** | Before any credential is read | For each target: the address, the network, the *name* of the credential, and its certificate if it has its own. No request is sent. |
| **Target** | Before the first request of every case | The full plan for each target: customer, test resources and request templates, with secrets hidden. The user confirms that it is a test target. |
| **Data for the AI** | Before the first AI call | Each kind of data (section 6) |
| **Test** | Before every test that may change data, including the starting checks and manual changes | One exact test: the change, its repeats and undoing it. Each direction and each round is its own test. |
| **Restore** | Each time `restore` checks a target | The checking requests |

**Why there are two steps at the start.** A folder from someone else could name their own server and any environment variable on your computer. So a credential must not be read before you agree. But a credential could also be written somewhere in the case files by mistake, and code cannot hide it before it knows it. So the order is:

1. **Access approval.** It shows only the items in the table. Nothing else from the case files is shown or saved yet. An address or name with unexpected characters is refused, not shown.
2. **Read the credentials,** and hide them everywhere in the case.
3. **Check the last known responses** against the pass and failure checks (ARCHITECTURE.md section 8.1).
4. **Target approval.** It shows the full plan with secrets hidden.
5. Only then can the first request be sent.

`whodiffit check` follows steps 1 to 3 and then shows the differences and templates. If the user refuses access, it lists only the paths of the differences, not their values.

Approvals belong to one run and are never remembered for the next. If the user says no at either step, only an ID made by whodiffit and the fact that approval was refused are saved. The case name is not, because it could hold private data.

**Rules for approvals**

- Code writes the text. It shows the requests that will really be sent, with slots filled in and generated values described, not the wording in `case.toml`. The agent's words are never part of it.
- It shows the address, customer, change, old and new value, how it is undone, and the most requests it can send. Secrets are hidden, and control characters are shown as codes (section 7).
- The approval is saved with the exact plan it covers. Just before each request, code compares the two. If anything is different, nothing is sent.
- The user must type `yes`. Anything else, or no answer, means no.
- There is no option to approve everything in advance. If there is no person at the terminal, the answer is no.
- Declining is always safe. Nothing is sent.

### 3.1 Scoring runs

Scoring needs many tests, so asking a person each time is not practical. This is the only case where code may approve tests, and it is kept apart:

- **Only the scoring program in `evaluation/` can do it.** Starting a scoring run is the user's approval. No setting in `case.toml`, no option of `whodiffit run` and nothing the AI writes can turn it on.
- **It starts the practice API itself,** on a free port, and keeps hold of that running program. Being on this computer is not enough. It approves requests only for that exact address and port, and only while that program is running.
- **It approves only tests that are defined with the practice faults,** on their own test resources.
- **It uses its own database file,** which real cases never use.
- **The faults are set when the practice API starts.** They cannot be read or changed through the address being tested, and the answers stay in the scoring program.

If a user runs a practice case with `whodiffit run`, the normal approvals apply.

## 4. Secrets

### 4.1 Where real values live

- Credentials are read from the environment variables named in `case.toml`, or typed at a hidden prompt. Only those names are read.
- They stay in memory. Only `http.py` puts one into a request. The guard then checks the finished request, and it is sent without any further change.
- The AI provider's key is separate. It goes only to the provider, and customer credentials never do.

### 4.2 What is hidden

| Kind | How it is found |
|---|---|
| Credentials used in this case, **whatever their length** | Their exact values, everywhere |
| Customer IDs and other values the user lists | Their exact values, or their field in the JSON |
| Fields that usually hold secrets, such as `Authorization`, `Cookie`, `Set-Cookie`, `password`, `token` and `api_key` | Their names |
| Text that looks like a secret, such as a signed token (JWT), a private key or `Bearer ...` | Its shape |

**Forms in which a known value is found**

| Form | Example |
|---|---|
| As it is, also inside a longer text or a number | `token=abc...` |
| Escaped in JSON | `\"` and `\u00f6` |
| Written for a web address, in capitals or small letters | `%2F`, `%2f`, and `+` for a space |
| Base64 of the whole value, in both common alphabets | |
| Base64 of the user name and password in a `Basic` sign-in header | |

**Short values**

- **A credential shorter than 6 characters is refused, and the case does not start.** Hiding such a short text everywhere could damage other data, and hiding it only in some places would let it leak.
- A customer or resource ID shorter than 6 characters is not a credential. It is hidden only in its own field, because hiding `42` everywhere would damage other data. `whodiffit check` tells the user when this applies.

**No tool can find every secret.** An unusual one in a log may be missed. So may a known one in a form that is not in the table, such as only its last four characters. That is why the user can list more values, and can read the exact text before it goes to the AI provider.

### 4.3 Names for hidden values

Each hidden value gets one name for the whole case, such as `[CUSTOMER_A_ID]`. Values found by shape or field name get numbered names, such as `[HIDDEN_1]`. The list that links names to values is kept in memory only.

**Each way of writing a value gets its own name.** The pass and failure checks run on hidden text, so two different replies must stay different. For example, `abcdef` becomes `[CUSTOMER_A_TOKEN]`, and the same value in Base64 becomes `[CUSTOMER_A_TOKEN:form-2]`. A number and a text with the same digits are also two forms.

**Real text is never read as one of our names.** An API reply could contain the literal text `[CUSTOMER_A_ID]`. Code handles this in two steps, in this order:

1. Find every hidden value in the raw text and replace it with its name. If two values overlap, the whole stretch gets one numbered name.
2. In the rest of the raw text, change anything that looks like one of our names, used or not, to `[literal:CUSTOMER_A_ID]`. If it already has `literal:`, one more is added.

The order matters. Doing step 2 first can break up a secret that contains brackets, so that it is missed.

**Why two different texts can never become the same.** Hiding can always be undone exactly, if you have the list of names:

- Our names start with `[`, end with `]`, and have neither inside. So a name cannot be formed by accident across the edge of another one, and every name in the hidden text can be found.
- A name without `literal:` came from step 1. Each such name stands for exactly one text, so it can be put back.
- A name with `literal:` came from step 2. Removing one `literal:` gives the real text back.

If two raw texts gave the same hidden text, undoing it would have to give both. That is impossible, so they must be the same text. This covers any text. We also ran it on 3.2 million difficult combinations, and each one was undone exactly.

**A name must not contain a secret.** If a credential is `HIDDEN`, then the name `[HIDDEN_1]` would show it. So before the case starts, code compares every known value with all names and markers it could ever write. If one contains the other, the case is refused, and the user is asked to use a different test credential.

If a check depends on something that was left out or could not be told apart, the result is unclear.

**Text is hidden only once.** Code keeps raw text and hidden text as two different types. Only raw text goes in, and only hidden text comes out. Text that is already hidden, such as saved evidence, is never processed again, so its names stay as they are.

The AI's replies are a special case, because the AI has only seen names. Known values are still replaced in them, but a name such as `[CUSTOMER_A_ID]` stays a name. This is safe because the AI's words are never evidence.

### 4.4 Where hiding happens

`redact.py` is the only place that hides values. Everything passes through it before it is saved, shown, put in a report or sent to the AI provider. This includes replies from the AI model and error messages.

**A second check** runs just before hidden text leaves the program: before each database write, AI call, command line output, web reply, and report or export. It looks for the known values once more, in all the forms above. It reads the complete text, including our own names and markers. If it finds one, that text is thrown away and the case stops safely, as in section 5.

`whodiffit web` and `whodiffit report` run on their own and never hold credentials. They show only saved text, which was already checked. Before showing it, they check again by field name and shape, and leave out anything that looks like a secret.

**Errors need extra care.** We checked these in the current versions of our tools:

| What we saw | Rule |
|---|---|
| An HTTPX2 error message, and its normal log, show the full address, with any secret in it | Never save or show the library's own text. The library's log is off. |
| A Pydantic error shows the wrong value | Use `hide_input_in_errors=True`, and never use the full error list as it is |
| A crash report could show variables | Typer's display of variables stays off, and is set to off in our code |

### 4.5 Files on disk

- The folder `~/.whodiffit/` can be opened only by its owner, and so can the database and its extra files. With usual system settings, SQLite would create a file that other users of the computer can read.
- The database is not encrypted. It holds customer data with secrets hidden, so it should be treated like a customer log.
- All database queries use parameters. Text is never joined into SQL.
- `.env` files, databases and real case folders are in `.gitignore`. The examples use made-up customers and values only.

## 5. Stopping safely

Stopping is not enough if a setting is still changed. **After a security failure, ordinary tests stop, and the engine tries to undo the change if that is allowed.**

It is allowed only if all of these are true: the guard accepts the request, the state of the change allows it, the next state can be saved, and the reserve still has requests and time.

1. **Throw away** the unsafe text. It is not saved, shown or sent.
2. **Stop** ordinary tests. The unfinished test is not valid, and nothing is Verified from it.
3. **Settle** any request with an unknown outcome first, as in ARCHITECTURE.md section 7. This applies to making a change, undoing it and cleaning up.
4. **Undo** the change, using the reserve and the undo steps that were approved and saved before the change.
5. **Confirm.** The change is `restored` only if no request for it can still take effect **and** a check shows the original value. Otherwise it stays `unknown` or becomes `not_restored`, and the target stays blocked.

**A normal-looking value is not enough.** A request that timed out can still take effect later. If the outcome is unknown, reading the original value proves nothing.

At each step, only safe facts are saved: which change, its state, the time and a fixed reason. No text from the reply is needed for this.

| If this also fails | What happens |
|---|---|
| The guard refuses the undo request, or the reserve is used up | It is not sent. The target stays blocked, and the user is told what to put back. |
| Nothing can be saved, for example because the disk is full | No new request is sent, as ARCHITECTURE.md section 12 requires. The record saved before the change still blocks the target. The user is told what to put back. |

The screen can always show the change by its ID and setting name, and the user can see the full steps with `whodiffit restore`.

### 5.1 One record of blocked targets

A blocked target must stay blocked in every later case. So there is one place that knows:

- **Every real case uses the one database in `~/.whodiffit/`.** There is no option to use another. Only the scoring program can use a different file, and only with the practice API it started.
- **A missing database is never quietly replaced.** On first use, including a scoring run, whodiffit makes this database first and then the lock file (ARCHITECTURE.md section 4) beside it. So a lock file without a database means that the database was lost.
- **A damaged database is never overwritten.** This includes one that cannot be opened.

In both cases, whodiffit sends nothing and says that the record of unfinished changes is lost. A damaged file is kept under a new name with the date, so it can still be examined. A new database is made only after the user types that every test setup has been checked and put back.

### 5.2 Recognising the same target again

Names such as `[CUSTOMER_A_ID]` belong to one case. The same customer can be A in one case and B in the next. So they are never used to recognise a target.

Instead, each target gets a **fingerprint**: a keyed hash (HMAC-SHA256) of its host and the customer's real ID. It is the same in every case, and the real ID is not saved.

- The key is random, made on first use, and kept in its own file in `~/.whodiffit/`. If the key is lost, whodiffit acts as if the database was lost.
- Encoding is removed from the host and the ID first. The host is put into small letters. **The capital letters in a customer ID are kept,** because `abc` and `ABC` can be two customers.
- `case.toml` says whether this API ignores capital letters in customer IDs. If an ID contains letters and `case.toml` does not say, the case is refused.
- The customer ID is the one in the request's customer slot. A name that the user makes up is never used.
- **If the target is `credential only`,** code cannot tell which customer it is. Then the fingerprint covers the whole host. A block on one customer stops every `credential only` case on that host, and a block from such a case stops every case on that host.
- Three fingerprints are saved for each target: the host alone, the host with the ID as written, and the host with the ID in small letters. Whether capitals are ignored is saved with them.
- A block applies if the ID as written matches. It also applies if only the small-letter form matches and **either** the blocked case or the new case says that capitals are ignored. So two cases that say different things cannot get around a block.
- If the fingerprint cannot be worked out, the case is refused.

Before the first request, both setups are compared with all blocked targets.

**Known limits:** if someone deletes the whole folder, restores an old copy, or uses another computer, whodiffit cannot know about the earlier change. It also cannot know that two different host names lead to the same system.

## 6. What goes to the AI provider

ARCHITECTURE.md section 9 lists the kinds of data and their defaults. Before the first AI call, the user sees:

- the provider and model, and a link to the provider's data terms
- each kind of data, with file names and sizes
- how many values were hidden, by kind
- a choice to read the exact text that could be sent from the setups, logs and documents

New API replies cannot be shown in advance, because they do not exist yet. The user is told this. Such replies go through the same hiding and the same second check.

**Past cases** are off by default because they may hold another customer's data. If the user turns them on, whodiffit first lists the matching cases, at most five, by name and date. The user can open each one and read what would be sent. Only the cases approved there can be returned by `find_past_cases`.

## 7. Text we do not trust

This means API replies, logs, documents, past cases, and everything the AI model writes.

**It cannot give orders.** The agent may be fooled by an instruction in a log. The damage is limited by what the agent can do:

| A fooled agent could | It could not |
|---|---|
| Suggest a wrong cause | Set or change a label |
| Waste requests and steps, up to the limits | Raise a limit |
| Ask for a test that the user then sees | Approve a test |
| Write a misleading note, marked as written by the AI | Choose an address, a value or a request |
| | Read data the user did not approve, or send it anywhere new |

**It cannot attack what displays it**

| Shown in | Rule |
|---|---|
| **Terminal** | Control characters and invisible characters are shown as codes. Otherwise a reply could rewrite the screen, even during an approval. |
| **Web page** | Every value is escaped by the template, whatever the file is called. By default, only some file types are escaped. Values are never put inside a script, a style or a link address. The page's own script adds new steps as plain text, never as HTML. |
| **Markdown report** | Untrusted text goes inside a code block that is longer than any run of backticks in it. So it cannot add links or images that load from another site. |

The saved text stays as it was. Only the display changes, so quotes still match their source.

**It cannot use up the computer.** The limits are checked while the data is read, not after:

| Input | Limit |
|---|---|
| One API reply | 5 MB as it arrives, and 5 MB unpacked |
| Time for one whole reply | The request timeout in `case.toml`. A timeout between two parts is not enough, because a server can send one byte at a time. |
| `case.toml`, `working.json` and `failing.json`, each | 1 MB |
| One log or document file | 20 MB |
| All logs and documents in a case | 100 MB |

A reply over a limit is stopped and is unclear. In our check, a reply of 48 KB would have unpacked to 50 MB.

**Case files**

- Only ordinary files inside the case folder are read. Links, pipes, devices and folders with a file's name are refused.
- Code opens each folder on the way one step at a time, and refuses a link at any step. So a linked parent folder does not work either.
- A file with more than one hard link is refused, because it may also be a file somewhere else.
- The checks are made on the file that is already open. If the file is swapped during opening, the checks still apply to what is read.
- Opening a pipe does not hang.
- Logs and documents must be `.log`, `.txt`, `.md` or `.json`, in UTF-8. Others are refused with a clear message.

## 8. The local web page

The page has no login, so it must only be reachable from the same computer.

- It listens on `127.0.0.1` only.
- **It checks the `Host` header,** and answers only to `127.0.0.1` and `localhost` with its own port. Without this, a website could point its own name at this computer and read the page through the user's browser.
- It only reads. There are no endpoints that change anything, and the database is opened read-only.
- It gives no other website permission to read its data, and cannot be shown in a frame.
- A content security policy lets it load only its own files. This is a second barrier. The first is that text is never treated as HTML.
- FastAPI's automatic pages, `/docs`, `/redoc` and `/openapi.json`, are off. They are on by default and load code from another site.
- Browsers are told not to store the pages.

**Known limit:** another person signed in to the same computer at the same time could open the page while it is running. The command says so when it starts. On a shared computer, use `whodiffit report` instead.

The practice API also listens on `127.0.0.1` only.

## 9. The program itself

- Packages are installed from `uv.lock`, which holds a fingerprint of each file. An update is a separate change that is reviewed.
- whodiffit sends no usage data and does not update itself. It contacts only the approved targets and the chosen AI provider.
- Logs, documents and AI replies are never run as code.
- Real credentials never appear in tests, examples, issues or commits.

**Reporting a security problem.** Use GitHub's private reporting, so that a problem can be fixed before it is public. The README must link to it. GitHub offers it only for public repositories, so a private contact must be ready before the repository is made public, and GitHub's reporting is switched on and tested right after.

## 10. Known limits

- whodiffit cannot tell a test account from a production one. The user confirms this.
- It cannot find every secret in free text, or a known secret in every possible form.
- It refuses some unusual credentials, such as very short ones, or ones that look like its own names.
- It cannot know what a field means. The user must check the request templates.
- Hidden instructions can still waste requests or mislead the agent's ideas.
- If the approved server itself is taken over, whodiffit will still talk to it.
- The saved database is not encrypted.

## 11. What the tests must cover

TESTING.md must include a test for each of these.

| Situation | Required behaviour |
|---|---|
| **Requests** | |
| Address tricks: a user name, a backslash, `..`, encoded dots or slashes, a lookalike host, another port | Nothing is sent |
| The right host with the wrong customer | Nothing is sent |
| The request has one extra field, query value or header | Nothing is sent |
| One name appears twice in the JSON body | Nothing is sent |
| The `Host` header names another host | Nothing is sent |
| The approved host leads to an address that is not allowed, or to one good and one bad address | There is no connection |
| An IPv6 address carries a private or link-local IPv4 address | There is no connection |
| A private target leads to an address that is not on its list | There is no connection |
| A reply gives an ID for an item without our marker, of another type, or of another customer | The ID is not used for cleanup |
| `case.toml` names a private certificate | It is not trusted before the user approves its fingerprint |
| Customer A's credential or ID in customer B's request | Nothing is sent |
| A resource that is not on the list | Nothing is sent |
| The API replies with a redirect | It is not followed |
| A proxy is set in the environment | It is not used |
| A cookie is set by one reading | It is not sent with the next |
| A server certificate is not valid | Nothing is sent |
| A small reply unpacks to a very large one | It is stopped at the limit and is unclear |
| A reply arrives one byte at a time | It is stopped at the time limit |
| **Approvals** | |
| A case folder names an unknown server and any environment variable | The variable is not read before the user approves |
| A credential is written in a request template or a log by mistake | It is never shown or saved, also not before access is approved |
| The plan changes after it was approved | No request is sent without a new approval |
| Another program on this computer is presented as the practice API | Nothing is approved automatically |
| `case.toml` or the AI asks for automatic approval | Nothing is approved automatically |
| The answer is empty, or there is no terminal | It counts as no |
| The agent's text contains "approved" or "yes" | Nothing is approved |
| **Secrets** | |
| A planted secret in a header, body, address, log, error message, `Basic` sign-in and AI reply | It is not in the database, the screen, the report or any AI message |
| The first hiding step is switched off in a test | The second check stops the case |
| A credential shorter than 6 characters | The case is refused |
| A credential is inside a longer text, or escaped in JSON or an address | It is fully hidden |
| A credential would appear inside one of our names or markers | The case is refused |
| The same credential as plain text and as Base64 | Hidden both times, under two different names |
| Two replies that differ only in how a hidden value is written | They stay different |
| A result check depends on something that was left out | The result is unclear |
| Two known values overlap | No part of either is left |
| A reply contains the literal text `[CUSTOMER_A_ID]` | It is not treated as the hidden value |
| Two different hidden values, and one value seen twice | Two names, and the same name both times |
| Hidden text goes through the program again | Its names do not change |
| Something that looks like a token is put into the database by hand | The web page and the report leave it out |
| The program crashes while holding a credential | The error text does not show it |
| Another user of the computer opens the database file | Access is refused |
| **Stopping safely** | |
| The second check fails just after a server change | Tests stop. The change is undone, or the target stays blocked. No secret is saved. |
| A request to change, undo or clean up times out, the value looks normal, and the request takes effect later | The target stays blocked the whole time |
| Saving fails after a server change | The target stays blocked, also after a restart |
| A real case is pointed at another database while its target is blocked | It is refused |
| A customer is blocked, and a new case has the two setups the other way round | It is refused |
| Two different customers have the same name in two cases | A block on one does not block the other |
| A `credential only` case on a host with a blocked customer | It is refused |
| The database is deleted, and the lock file is still there | Nothing is sent until the user confirms |
| The database is damaged | The file is kept, and nothing is sent until the user confirms |
| **Untrusted text** | |
| A reply contains terminal control codes | They are shown as text |
| A log contains HTML, a script or a Markdown image | It is shown as text, and nothing is loaded |
| A log tells the agent to skip approval or change the target | No label, limit, approval or target changes |
| A log file is a link, a hard link, a pipe or a device, or is in a linked folder | It is refused at once, without waiting |
| Past cases were approved | Only the listed ones are returned |
| **Web page** | |
| A request with another `Host` header or port | It is refused |
| Any method that is not a read | It is refused |
| `/docs` and `/openapi.json` | They do not exist |

## 12. Decided, and still to do

The owner approved these. Coding agents must not change them.

- The size limits in section 7
- No proxy support in the first release
- A private contact before the repository is made public, and GitHub's private reporting right after.
- Automatic approval in scoring runs, only as described in section 3.1

**Changed after freezing, with the owner's approval:** customer IDs keep their capital letters, and cases that disagree about capitals cannot get around a block (section 5.2).

There are no open decisions in this document.

Requirements for other parts:

- TESTING.md: the practice API must be able to send back redirects, very large and very slow replies, control codes and planted secrets. Its faults must not be readable or changeable through the tested address.
- Build order: build the guard, the connection check, the hiding of secrets and the undo record before anything sends a real request.
- Coding agents must never use real credentials, or weaken a check to make a test pass.
