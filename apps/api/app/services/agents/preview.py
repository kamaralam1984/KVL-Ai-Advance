"""Agent preview / configuration simulator (Phase 10.8, spec §5), ADR-1001.

Shows what the runtime would assemble for the current *draft*: the system prompt
(platform rules first, then the compiled business instructions), the knowledge
evidence a sample question would retrieve (real, read-only search), and, when an
Anthropic key is configured, one sample reply from the configured model.

Never: places calls, runs tools, writes CRM data, or stores the preview text.
"""

from __future__ import annotations

import uuid
from typing import Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.tenancy import TenantContext
from app.db.models_agents import AiAgent
from app.services.agents import compile as comp
from app.services.kb.access import visible_collection_ids
from app.services.voice.adapters.base import VoiceProviderError
from app.services.voice.context import CallContext, Evidence, build_request, build_system
from app.services.voice.conversation import Conversation
from app.services.voice.policy import SessionPolicy, clamp_response

MAX_HISTORY: Final = 6
REPLY_NOTE: Final = (
    "Generated preview from the current draft. Real calls may differ; nothing was sent or saved."
)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["caller", "agent"]
    text: str = Field(min_length=1, max_length=500)


def _evidence(
    ctx: TenantContext, collection_ids: list[str], query: str, max_evidence: int
) -> list[Evidence]:
    from app.services.kb import search as kbsearch
    from app.services.kb.embeddings import get_embedder

    if not ctx.can("kb.view") or not collection_ids:
        return []
    allowed = {str(x) for x in visible_collection_ids(ctx)}
    scope = [uuid.UUID(c) for c in collection_ids if c in allowed]
    items = kbsearch.evidence(
        ctx.db, ctx.tenant_id, scope, query,
        max_evidence=max_evidence, token_budget=get_settings().kb_context_token_budget,
        embedder=get_embedder(),
    )  # fmt: skip
    return [
        Evidence(
            i["source_id"],
            i["title"],
            i["text"],
            i["anchor"],
            i["priority"],
            i["updated"],
            i["stale"],
        )
        for i in items
    ]


async def preview(
    ctx: TenantContext, agent: AiAgent, message: str, history: list[Turn]
) -> dict[str, Any]:
    cfg = comp.parse(agent.draft_config)
    instructions = comp.compile_instructions(cfg)
    policy = comp.session_policy(cfg)
    if not policy.disclosure_text:
        policy = SessionPolicy(disclosure_text="(no disclosure configured yet)")
    system = build_system(policy, instructions, CallContext())
    evidence = await run_in_threadpool(
        _evidence, ctx, cfg.knowledge.collection_ids, message, cfg.knowledge.max_evidence
    )
    conv = Conversation()
    for t in history[-MAX_HISTORY:]:
        if t.role == "caller":
            conv.add_caller(t.text)
        else:
            conv.add_ai(t.text)
    conv.add_caller(message)
    request = build_request(
        system=system,
        conversation=conv,
        policy=policy,
        evidence=evidence if cfg.knowledge.collection_ids else None,
    )
    out: dict[str, Any] = {
        "system_prompt": system,
        "compiled_instructions": instructions,
        "user_turn": request.messages[-1].text,
        "evidence": [
            {
                "title": e.title,
                "anchor": e.anchor,
                "priority": e.priority,
                "stale": e.stale,
                "text": e.text,
            }
            for e in evidence
        ],
        "tools": [],
        "side_effects": "none",
        "reply": None,
        "generated": False,
        "note": None,
    }
    key = get_settings().anthropic_api_key
    if not key:  # unset or empty in .env
        out["note"] = "ANTHROPIC_API_KEY is not set: showing the assembled configuration only."
        return out
    from app.services.voice.adapters.claude import ClaudeLlm

    llm = ClaudeLlm(key.get_secret_value())
    text: list[str] = []
    try:
        stream = await llm.start(request)
        async for d in stream.deltas():
            if d.kind == "text":
                text.append(d.text)
            elif d.kind == "error" and d.error is not None:
                raise d.error
    except VoiceProviderError as exc:
        out["note"] = f"The model could not generate a preview ({exc.code})."
        return out
    reply, _ = clamp_response(policy, "".join(text).strip())
    out.update({"reply": reply, "generated": True, "note": REPLY_NOTE})
    return out
