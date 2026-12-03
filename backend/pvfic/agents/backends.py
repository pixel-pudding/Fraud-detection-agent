"""Model backends behind one narrow interface.

An agent gathers evidence with code, drafts candidate claims, and asks a
backend to emit the final claim list. ``MockBackend`` passes the drafts
through and is the default, so the whole pipeline runs offline and
deterministically with no API key. A hosted backend instead sends the evidence
and the claim schema to a model and parses the claims it returns.

The verifier, the citation gate and the compiler are identical in both cases,
so a mock run and a live run are directly comparable.
"""
from __future__ import annotations

import json
import os
import random
from dataclasses import dataclass, field
from typing import Any, Protocol

from pvfic.claims.schemas import Claim

CLAIM_SCHEMA_PROMPT = """You are an investigation agent in an auditable fraud
system. You may not write prose and you may not state a number you have not
read from the evidence below. Emit ONLY a JSON array of claims.

Each claim: {"claim_type": LOOKUP|AGGREGATE|MOTIF|TEMPORAL|LINK|INFER,
             "subject": str, "predicate": str, "expected_value": value,
             "params": {...}, "evidence_row_ids": [...],
             "supporting_claim_ids": [...]}

A deterministic verifier re-executes every claim against the case snapshot and
a citation gate checks that the rows you cite are exactly the rows the value
rests on. Amounts are integer cents. An INFER claim asserts no number and must
name the claims it rests on. A claim that cannot be recomputed is discarded.
Do not guess.
"""


@dataclass
class Usage:
    calls: int = 0
    prompt_chars: int = 0
    completion_chars: int = 0

    def add(self, prompt: int, completion: int) -> None:
        self.calls += 1
        self.prompt_chars += prompt
        self.completion_chars += completion


class Backend(Protocol):
    name: str

    def emit_claims(self, agent: str, drafts: list[Claim], context: dict) -> list[Claim]: ...


@dataclass
class MockBackend:
    """Deterministic stand-in. ``faults`` turns it into a careless analyst."""

    name: str = "mock"
    seed: int = 3
    faults: dict[str, float] = field(default_factory=dict)
    usage: Usage = field(default_factory=Usage)
    # claim_id -> fault family, so the benchmark can score what it injected
    # without the claim model carrying a field that only exists for testing.
    injected: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.rnd = random.Random(self.seed)

    def emit_claims(self, agent: str, drafts: list[Claim], context: dict) -> list[Claim]:
        self.usage.add(len(json.dumps(context, default=str)), 120 * len(drafts))
        if not self.faults:
            return drafts
        from pvfic.eval.faults import corrupt

        out = []
        for claim in drafts:
            corrupted, family = corrupt(claim, self.faults, self.rnd, context)
            if family:
                self.injected[corrupted.claim_id] = family
            out.append(corrupted)
        return out


@dataclass
class AnthropicBackend:
    """Live backend. Set ANTHROPIC_API_KEY and pass --backend anthropic."""

    model: str = "claude-sonnet-4-5"
    name: str = "anthropic"
    usage: Usage = field(default_factory=Usage)

    def emit_claims(self, agent: str, drafts: list[Claim], context: dict) -> list[Claim]:
        import anthropic

        client = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
        prompt = (f"Agent: {agent}\n\nEvidence:\n"
                  f"{json.dumps(context, indent=2, default=str)[:60000]}\n\n"
                  "Emit the JSON array of claims now.")
        message = client.messages.create(
            model=self.model, max_tokens=4096, system=CLAIM_SCHEMA_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in message.content if block.type == "text")
        self.usage.add(len(prompt), len(text))
        return _parse(text, agent, drafts)


@dataclass
class OpenAICompatBackend:
    """OpenAI, Gemini's OpenAI-compatible endpoint, or a local Ollama server."""

    model: str = "gpt-4o-mini"
    base_url: str | None = None
    api_key_env: str = "OPENAI_API_KEY"
    name: str = "openai-compat"
    usage: Usage = field(default_factory=Usage)

    def emit_claims(self, agent: str, drafts: list[Claim], context: dict) -> list[Claim]:
        from openai import OpenAI

        client = OpenAI(api_key=os.environ.get(self.api_key_env, "none"),
                        base_url=self.base_url)
        prompt = (f"Agent: {agent}\n\nEvidence:\n"
                  f"{json.dumps(context, indent=2, default=str)[:60000]}")
        response = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": CLAIM_SCHEMA_PROMPT},
                      {"role": "user", "content": prompt}],
        )
        text = response.choices[0].message.content or ""
        self.usage.add(len(prompt), len(text))
        return _parse(text, agent, drafts)


def _parse(text: str, agent: str, drafts: list[Claim]) -> list[Claim]:
    """Parse a model's JSON claims, rebuilding them through the frozen schema.

    Anything that does not validate is dropped rather than patched: a claim the
    schema rejects is one the verifier could not have checked.
    """
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end < 0:
        return []
    try:
        raw: Any = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return []
    if not isinstance(raw, list):
        return []
    template = drafts[0] if drafts else None
    out: list[Claim] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or template is None:
            continue
        try:
            from pvfic.claims.schemas import EvidenceReference
            rows = [str(r) for r in (item.get("evidence_row_ids") or [])]
            out.append(Claim(
                claim_id=f"{template.case_id}-L{i + 1:03d}",
                case_id=template.case_id,
                claim_type=item["claim_type"],
                subject=str(item.get("subject", template.subject)),
                predicate=str(item.get("predicate", "model_claim")),
                expected_value=item.get("expected_value"),
                source_agent=agent,
                supporting_claim_ids=[str(s) for s in (item.get("supporting_claim_ids") or [])],
                evidence_refs=[EvidenceReference(source_table="transactions", row_id=r)
                               for r in rows],
                params=item["params"],
            ))
        except Exception:
            continue
    return out


def build(spec: str) -> Backend:
    """``mock`` | ``anthropic[:model]`` | ``openai[:model]`` | ``gemini[:model]`` | ``ollama[:model]``."""
    kind, _, model = spec.partition(":")
    if kind == "mock":
        return MockBackend()
    if kind == "anthropic":
        return AnthropicBackend(model=model or "claude-sonnet-4-5")
    if kind == "openai":
        return OpenAICompatBackend(model=model or "gpt-4o-mini")
    if kind == "gemini":
        return OpenAICompatBackend(
            model=model or "gemini-2.5-flash", api_key_env="GEMINI_API_KEY",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/")
    if kind == "ollama":
        return OpenAICompatBackend(model=model or "llama3.1",
                                   base_url="http://localhost:11434/v1")
    raise SystemExit(f"unknown backend {spec!r}")
