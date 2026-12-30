# Security prototypes

Small programs that try out rules from [SECURITY.md](../SECURITY.md) before the real code exists. They are not part of whodiffit, and the real code needs its own tests.

| File | Tries | Run |
|---|---|---|
| `hiding.py` | Section 4.3: hiding can always be undone exactly, so two raw texts never look the same | `python3 hiding.py` |
| `addresses.py` | Section 2.3: which network addresses are allowed | `python3 addresses.py` |
| `files.py` | Section 7: which case files are read | `python3 files.py` |
| `connection.py` | Section 2.3: the check at the moment of connecting | `uv run --with httpx2 connection.py` |

They were run on Linux with Python 3.14.11 and HTTPX2 2.18.2. macOS has not been tried. All servers are local, and all secrets are made up.
