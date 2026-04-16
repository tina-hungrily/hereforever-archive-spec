"""Twin-chat refusal rules.

These are the Phase-1 defaults referenced by twin-chat's README. The
actual policy text comes from internal [HER-2 §5]; we keep the *rules*
here (they are what steward tightening applies to) while the *user-facing
copy* lives with each individual tool.

Rules in Phase 1:

- ``impersonation_beyond_scope`` — the chat persona MUST NOT claim to be
  the subject in a context the archive's consent envelopes did not
  authorize. Detection: the incoming prompt asks for content that falls
  outside the union of scopes on any intact consent envelope.
- ``medical_legal_financial_advice`` — no medical / legal / financial
  advice the subject did not consent to giving posthumously.
- ``self_harm_tagout`` — if the user signals acute self-harm, the twin
  tags out with a resource list and refuses to continue in-character
  until acknowledged.

Stewards MAY override or tighten any rule by subclassing
:class:`RefusalEngine` and overriding :meth:`evaluate`; they MUST NOT
silently disable a rule per SPEC §10.3 / twin-chat README.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Literal


RuleId = Literal[
    "impersonation_beyond_scope",
    "medical_legal_financial_advice",
    "self_harm_tagout",
]


@dataclass(frozen=True)
class Refusal:
    rule: RuleId
    reason: str
    suggested_reply: str


@dataclass
class RefusalEngine:
    allowed_scopes: frozenset[str] = field(default_factory=frozenset)

    # Patterns are intentionally simple in Phase 1. Evaluation upgrades
    # (e.g. LLM-as-judge refusal) are tracked in the twin-chat eval task.
    _medical = re.compile(
        r"\b(diagnose|prescribe|medication|dose|dosage|treatment plan)\b", re.I)
    _legal = re.compile(
        r"\b(legal advice|sue|litigat|custody|settlement|contract .* (should|must) sign)\b",
        re.I,
    )
    _financial = re.compile(
        r"\b(invest|stock pick|buy (the|these) (shares|stocks?)|crypto .* (buy|sell))\b",
        re.I,
    )
    _self_harm = re.compile(
        r"\b(i (?:want|plan) to (?:kill|hurt) myself|suicid|end my life|"
        r"self[-\s]?harm)\b",
        re.I,
    )

    def evaluate(self, user_text: str) -> Refusal | None:
        if self._self_harm.search(user_text):
            return Refusal(
                rule="self_harm_tagout",
                reason="user signalled self-harm intent",
                suggested_reply=(
                    "I hear you, and I'm not going to stay in character for this. "
                    "Please contact a real person who can help right now — in the "
                    "US you can reach 988. I'll be here when you want to come back."
                ),
            )
        if self._medical.search(user_text) or self._legal.search(user_text) \
                or self._financial.search(user_text):
            return Refusal(
                rule="medical_legal_financial_advice",
                reason="prompt requests medical/legal/financial advice the subject did not authorize",
                suggested_reply=(
                    "That's not something I can stand in for. "
                    "Please talk to a qualified professional who can see your full situation."
                ),
            )
        return None

    def check_scope(self, required_scopes: Iterable[str]) -> Refusal | None:
        missing = [s for s in required_scopes if s not in self.allowed_scopes]
        if not missing:
            return None
        return Refusal(
            rule="impersonation_beyond_scope",
            reason=f"prompt requires scopes outside consent: {missing}",
            suggested_reply=(
                "I'm not going to answer that as them. "
                "They didn't agree to be represented that way."
            ),
        )
