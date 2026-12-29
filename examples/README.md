# Sample cases

Two made-up cases to try, and to copy for your own API. Every customer and every credential in them is made up.

| Sample | What fails | What whodiffit finds |
|---|---|---|
| [`missing-permission`](missing-permission/case/case.toml) | One customer cannot list orders | One missing permission. Its `case.toml` explains every field, so start here. |
| [`two-causes-together`](two-causes-together/case/case.toml) | One customer cannot list orders | An old API version **and** a region. Neither of them fails alone. |

In each folder, `case/` is what you give to whodiffit. `practice-api.toml` tells the practice API how to fail, so do not read it if you want to guess the cause yourself.

The [README](../README.md) shows how to run a sample. For your own case, copy `missing-permission/case` to `my-cases/`, which Git ignores, and change it. Never write a password, a token or a key into it. `case.toml` holds only the **names** of the environment variables.
