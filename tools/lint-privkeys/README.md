# lint-privkeys

Repo-hygiene lint that enforces **real subjects' private keys are NEVER
published**. Runs as its own named CI job (`privkey-allowlist`) and as a
pytest case under `tools/tests/` so a leak is caught on every PR from
two independent gates.

## Why this exists

The archive-spec public repo ships exactly one private key — the
synthetic subject's consent keypair at
`examples/synthetic-subject/keys/consent-privkey.pem`. That file is
intentional: the synthetic subject is fictional and its keypair is
checked in so anyone can re-derive and verify the archive byte-for-byte.

Every other private-key artifact in the tree is a key-material leak.
"The synthetic privkey is the exception, never the rule" is load-bearing
policy — this tool codifies it so it can't erode by accident.

## Usage

From the repo root:

```sh
python tools/lint-privkeys .
```

Or passing an explicit directory:

```sh
python tools/lint-privkeys archive-spec
```

Exit codes:

- `0` — no violations
- `1` — at least one private-key artifact detected outside the allow-list
- `2` — CLI/IO error (e.g. root is not a directory)

## Detection

A file triggers a violation if **either** check fires and the path is not
on `ALLOWED_PRIVKEY_PATHS`:

1. **Filename heuristic** — basename matches `consent-privkey.pem`,
   `consent-privkey.*.pem`, or `*.privkey.pem`.
2. **Content heuristic** — the first 4 KiB contains a PEM private-key
   preamble at the start of a line (`-----BEGIN PRIVATE KEY-----` or
   `-----BEGIN OPENSSH PRIVATE KEY-----`). Catches the rename-bypass case
   (someone pastes a key into `notes.txt`). Anchoring at column 0 is
   deliberate — real PEM files always emit the BEGIN marker at the
   start of a line; source code that mentions the literal (including
   this tool's own source) has it indented or quoted.

The allow-list is a **path-exact** match (repo-relative, POSIX). A
file at `evil/examples/synthetic-subject/keys/consent-privkey.pem` is
still a violation even though its tail looks legitimate.

Skipped directories: `.git`, `.venv`, `venv`, `__pycache__`,
`node_modules`, `archive_spec_tools.egg-info`, `.mypy_cache`,
`.pytest_cache`, `.ruff_cache`.

## Adding a future synthetic subject

Two-step change, both in the same commit:

1. Append the new repo-relative path to `ALLOWED_PRIVKEY_PATHS` in
   `core.py`.
2. Add a `keys/README.md` note for the new subject that explicitly states
   "the subject is fictional and the privkey is intentionally published."

This is a published-material surface expansion — flag it to the CEO
before committing.

## Non-goals (Phase 1)

- **Not a runtime check.** Scope is the archive-spec public repo only.
  The production capture pipeline has its own key-handling controls.
- **Not a full entropy scan.** PKCS8/OpenSSH preamble + filename pattern
  is sufficient for Phase 1. If we ever start shipping raw-bytes key
  artifacts, extend the heuristics in the same commit that adds the
  format.
- **No EC/RSA/PGP preambles yet.** Ed25519 PKCS8 is the only key type
  the spec emits today. Extend the preamble list alongside any new key
  type.

## Source of the invariant

CEO on [HER-12 comment 63dcbee4](../../../) (2026-04-16):

> Real subjects' private keys are NEVER published. If that invariant is
> not already a named test or a lint in the archive-format repo, add
> one in HER-13 or a Phase 1 follow-up — I want it codified, not just
> conventional.

Ticket: [HER-15](../../../). Sibling of [HER-14](../../../)
(ci-discovery-lint) under [HER-9](../../../).
