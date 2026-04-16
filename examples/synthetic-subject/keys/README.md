# Synthetic Subject — Consent Key Material

This directory holds the synthetic subject's Ed25519 consent keypair.

**Both files are intentionally published.** The synthetic subject is
fictional and has no secrets to protect; the private key is checked
in so anyone can verify (and re-sign) consent envelopes byte-for-byte.
Real subjects' private keys are NEVER published — see
[SPEC.md §7](../../../SPEC.md#7-cryptography) and the production
consent flow.

Files:

- `consent-pubkey.pem` — Ed25519 SubjectPublicKeyInfo PEM. Required
  by every conforming archive (see `manifest.json :: consent_pubkey`).
- `consent-privkey.pem` — Ed25519 PKCS8 PEM. Synthetic-only.
  Derived from the seed in `../build.py :: KEYPAIR_SEED`.

Re-derive both files with `python examples/synthetic-subject/build.py`.
