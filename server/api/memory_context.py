"""Bounded, read-only context for external agents and the context preview UI."""

from dataclasses import asdict, replace

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from mycelium.budget import count_tokens
from mycelium.evidence_budget import fit_memory_evidence
from mycelium.evidence_rendering import render_memory_evidence
from mycelium.operations import RetrievalRequest
from server.runtime import get_mem

router = APIRouter()


class ContextRequest(BaseModel):
    query: str = Field(default="", max_length=16000)
    budget_tokens: int = Field(default=6000, ge=256, le=32768)
    session_id: str | None = Field(default=None, min_length=1, max_length=256)


class SearchRequest(ContextRequest):
    query: str = Field(min_length=1, max_length=16000)
    limit: int = Field(default=6, ge=1, le=6)


class SourcesRequest(BaseModel):
    claim_ids: list[str] = Field(min_length=1, max_length=20)
    budget_tokens: int = Field(default=6000, ge=256, le=32768)


def _status(mem):
    build = mem.consolidation_status().as_dict()
    reviews = {
        "reconciliation": len(mem.artifacts.list_reconsolidation_proposals(status="pending")),
        "identity": sum(d.review_state == "review_required" for d in mem.artifacts.list_entity_resolution_decisions()),
        "organization": sum(p.status == "pending" for p in mem.artifacts.list_organization_proposals()),
    }
    preamble = (
        "# Mycelium memory context\n\n"
        f"Sources awaiting Build Memory: {build['pending_sources']}. "
        f"Statements awaiting wiki organization: {build['pending_claims'] + build['retryable_failures']}. "
        f"Pending reviews: {sum(reviews.values())}.\n\n"
        "Use this as evidence, preserving attribution and unresolved reviews. "
        "Search further with `mycelium search QUERY`; inspect cited claims with "
        "`mycelium sources CLAIM_ID ...`.\n\n"
    )
    return build, reviews, preamble


@router.post("/context")
async def context(req: ContextRequest):
    mem = get_mem()
    _, _, preamble = _status(mem)
    try:
        result = await mem.retrieve_context(RetrievalRequest(
            query=req.query, budget_tokens=req.budget_tokens - count_tokens(preamble),
            session_id=req.session_id,
        ))
        # Retrieval may await a model while a correction or a Build finishes.
        build, reviews, preamble = _status(mem)
        evidence = fit_memory_evidence(result.evidence, lambda value:
            count_tokens(preamble + render_memory_evidence(value)) <= req.budget_tokens)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = replace(result, evidence=evidence,
                     page_references=mem.retriever.context_builder.page_references(evidence),
                     trace={**result.trace, "rendered_claim_ids": list(evidence.claim_ids)},
                     rendered_context=preamble + render_memory_evidence(evidence))
    return {**asdict(result), "build_status": build, "pending_reviews": reviews}


@router.post("/search")
async def search(req: SearchRequest):
    if not req.query.strip():
        raise HTTPException(status_code=422, detail="Search query must not be empty")
    try:
        return asdict(await get_mem().retriever.search_evidence(
            req.query, limit=req.limit, budget_tokens=req.budget_tokens,
        ))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/sources/read")
async def sources(req: SourcesRequest):
    try:
        mem = get_mem()
        # Unknown IDs are an input error, distinct from a source with no active support.
        for claim_id in req.claim_ids:
            mem.artifacts.get_claim(claim_id)
        evidence = mem.retriever.source_evidence(
            req.claim_ids, budget_tokens=req.budget_tokens,
        )
        return {"evidence": asdict(evidence), "rendered_context": render_memory_evidence(evidence)}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Claim not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
