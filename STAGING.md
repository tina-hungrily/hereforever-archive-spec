# Staging — internal note

This directory (`archive-spec/`) is the **local staging area** for what
will become the public `hereforever/archive-spec` repository (or the
fallback `hereforever-archive`, `hereforeverorg`, or `her-foundation`,
per HER-9 §7 sign-off). It currently lives inside the HereForEver
product monorepo because the public GitHub org has not yet been claimed.

## Why this exists in the monorepo

- HER-9 sign-off (CEO, 2026-04-16) approved local scaffolding to
  proceed immediately, but `git push` to a public remote HOLDS on
  board approval `a5dcf5be-7f85-4c81-a381-b045812cc05b` confirming
  the actual GitHub org URL.
- We do not want this work paused pending an irreversible namespace
  claim — the spec text is the long pole.

## What happens when the org is approved

1. CEO confirms the actual repo URL on HER-9.
2. CTO extracts this directory into a new repository (preserving the
   commit history of just this subtree via `git subtree split`).
3. CTO pushes the extracted history to the approved URL.
4. CTO links the public repo back from this monorepo (replace this
   `STAGING.md` with a single-line `MOVED.md` pointing to the public
   URL, retain a snapshot here as a redundancy copy).

## Until then

- Treat the contents of this directory as if it were already public.
  No HereForEver-internal data, no closed-source dependencies, no
  references to internal tooling that an outside reader cannot follow
  through the spec alone.
- Internal HER-X issue links in this directory point to
  `https://example.invalid/HER/issues/HER-X` deliberately — those
  links MUST remain non-resolving from outside HereForEver. The
  references are for traceability, not for the public reader.

## What this is NOT

- This is **not** a published spec yet. The v1.0 tag waits on the
  Phase 1 scaffold + tools + evals + the public push.
- This is **not** a workspace package of the product monorepo. It is
  not in `pnpm-workspace.yaml` and has no link to the product build.
