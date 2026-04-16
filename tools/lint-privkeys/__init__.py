"""lint-privkeys (HER-15).

Repo-hygiene lint that walks the archive-spec tree and fails loudly if any
file looks like an Ed25519 (or other PKCS8) private key unless the path is
on the Phase 1 allow-list. Only the synthetic subject is allow-listed.

See ``core.py`` for detection rules and ``README.md`` for policy.
"""
