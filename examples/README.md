# Sample cases

Two made-up cases to try, and to copy for your own API. Every customer and every credential in them is made up.

| Sample | What fails | What whodiffit finds |
|---|---|---|
| [`missing-permission`](missing-permission/case/case.toml) | One customer cannot list orders | One missing permission. Its `case.toml` explains the fields, so start here. |
| [`two-causes-together`](two-causes-together/case/case.toml) | One customer cannot list orders | An old API version **and** a region. Neither of them fails alone. |

In each folder, `case/` is what you give to whodiffit. `practice-api.toml` tells the practice API how to fail, so do not read it if you want to guess the cause yourself.

The [README](../README.md#try-it-with-a-sample-case) shows how to run the first sample, step by step. The second one works in the same way, with its own names and made-up credentials. In the first terminal:

```bash
uv run python -m practice_api examples/two-causes-together/practice-api.toml my-cases/requests-2.jsonl
```

In the second terminal, copy the case, and put the port that you see into both addresses in `my-cases/second-case/case.toml`:

```bash
cp -R examples/two-causes-together/case my-cases/second-case
```

Then run it:

```bash
export CUSTOMER_A_TOKEN=made-up-token-for-8001
export CUSTOMER_B_TOKEN=made-up-token-for-8002
uv run whodiffit run my-cases/second-case --no-ai
```

## Your own case

Copy `missing-permission/case` to `my-cases/`, which Git ignores, and change it. Delete the files in its `logs/` and `docs/`, or put your own there, because the AI agent reads them. Never write a password, a token or a key into the case. `case.toml` holds only the **names** of the environment variables.
