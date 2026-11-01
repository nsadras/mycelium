"""Authoritative high-level memory lifecycle."""

from __future__ import annotations

from mycelium.dream import ConsolidationProcess
from mycelium.lifecycle_transaction import LifecycleTransaction, mutation_lock
from mycelium.encoder import Encoder
from mycelium.operations import (
    ConsolidationRequest,
    ConsolidationResult,
    IngestionResult,
    RememberRequest,
    RememberResult,
    RetrievalRequest,
    RetrievalResult,
    SourceInput,
)
from mycelium.retrieval import MemoryRetriever


class MemoryPipeline:
    def __init__(
        self,
        encoder: Encoder,
        retriever: MemoryRetriever,
        consolidator: ConsolidationProcess,
    ) -> None:
        self.encoder = encoder
        self.retriever = retriever
        self.consolidator = consolidator
        self._build_lock = mutation_lock(encoder.artifacts.root)

    async def ingest_source(self, source: SourceInput) -> IngestionResult:
        return await self.encoder.ingest_source(source)

    async def remember(self, request: RememberRequest) -> RememberResult:
        async with self._build_lock:
            return await self.encoder.remember(request)

    async def retrieve_context(self, request: RetrievalRequest) -> RetrievalResult:
        return await self.retriever.retrieve(request)

    async def consolidate(
        self, request: ConsolidationRequest = ConsolidationRequest()
    ) -> ConsolidationResult:
        async with self._build_lock:
            LifecycleTransaction(self.encoder.artifacts.root, self.consolidator.materializer.wiki.wiki_dir).recover()
            source_ids = {
                source.source_id for source in self.encoder.artifacts.list_sources()
            }
            report, completed = await self.consolidator.run(
                encoder=self.encoder,
                dry_run=request.dry_run,
                include_deferred=request.include_deferred,
                source_ids=source_ids,
            )
            return ConsolidationResult(
                report=report, processed_episode_ids=tuple(completed)
            )
