# Using whodiffit

## Your own case

Copy `examples/missing-permission/case` into `my-cases/`, which Git ignores, and change these three files:

- `working.json`: the settings, the request and the last reply of the setup that works
- `failing.json`: the same for the setup that fails
- `case.toml`: the addresses, how to tell a pass from the failure, and what may be changed. The [sample](../examples/missing-permission/case/case.toml) explains the fields that most cases need.

Delete the sample's files in `logs/` and `docs/`, or put your own there. Then run `whodiffit check` on the folder. It sends nothing, and tells you what is missing.

- Use a test environment. whodiffit repeats requests, changes settings and puts them back. If it cannot confirm that a setting is back, it stops using that target and tells you what to put back.
- Write only the **names** of the environment variables with your credentials into the case, never a password, a token or a key.
- Name everything that may be changed, and how it is put back. What you leave out is not changed, and so it cannot be proven.

## With the AI agent

This part costs money. A case stops before the AI use that whodiffit measures can cost more than $2. You can change this limit in `case.toml`, and it is not a promise about the bill of the provider. With the made-up cases, a case cost half a cent or less on average, and none cost much more than one cent. Set `ANTHROPIC_API_KEY` to a key of the Anthropic API and leave out `--no-ai`. Before the first AI call, `whodiffit` hides the secrets that it recognises, offers to show you the text from your files, and asks you for each kind of data. New replies of your API are sent too, if you allow it. They cannot be shown before, because they do not exist yet.

If you have finished cases with the same API, endpoint, status and error code, `whodiffit` asks whether the agent may see them. This is off unless you say yes, because an old case can hold data of another customer. You see the newest five by name and date, can read what would be sent, and choose each one. An old case is only a hint. It never proves anything.

## Safety by design

- Tests run only in environments you approve.
- Requests that change data need your approval.
- Secrets that whodiffit recognises are hidden before anything is saved, shown or sent to an AI model. What it can miss is under [Known limits](#known-limits).
- The web page can be reached only from your own computer, loads nothing from the internet and changes nothing. Another person who is signed in to the same computer at the same time could open it, so use `report` on a shared computer.

## Updating

Get the new version, and run `uv sync --locked` again. If the form of the saved cases has changed, the next `run` or `restore` upgrades them. It first saves a copy next to them in `~/.whodiffit` and tells you its name. If the upgrade fails, nothing is changed. After such an upgrade, an older version refuses to open the cases.

## Known limits

- **Hiding secrets can also hide a clue.** Nobody can tell whether `expired` in `token: expired` is a status or a password, so everything in such a place is hidden, without exceptions. If your failure depends on such a word, look at the original log. The pass and failure checks still work with hidden values.
- It cannot find every secret in free text. You can list more values to hide, with `hidden_values` in `case.toml`.
- **A key that you encode by hand together with other text is not recognised.** An example is the Base64 form of `name:key`, written into a header in a case. This is also true for the key of the AI provider. So never write a real key into a case.
- **Damaged JSON with a secret in it is not saved in full.** If JSON has a mistake, nobody can tell where a secret in it ends. So everything after the first secret field is left out, up to the end of that JSON. If the JSON just stops at the end of a line, the lines after it can belong to the secret too. They are left out up to the first line that clearly starts something new, such as a line with a time or a log level. A name that ends in `:left-out` stands in its place, and the report says so. Damaged text of another kind, such as a Python dictionary with a missing quotation mark, can still show a secret.
- If you press Ctrl-C while a setting is just being put back, whodiffit does not send that request twice. The setting can then stay changed, and `whodiffit restore` helps you to put it back.
- The search in logs finds a letter with one accent whether or not you type the accent. It finds a letter with two accents, or a word right next to a new emoji, only as it is written in the file.
- **A failure without any reply, such as a timeout, cannot be investigated yet.** The case needs a last reply from both setups.
- Past cases are found only by an exact match, and everything that the failure must have in its reply has to be the same. A case that was saved by a version before 0.1.2 is not found, because the error code was not saved with it.
- It cannot prove a cause that it cannot change, such as a hidden setting at the API provider.
