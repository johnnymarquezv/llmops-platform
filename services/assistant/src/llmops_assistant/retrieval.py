"""Optional LlamaIndex/Qdrant retrieval boundary."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class RetrievedDocument:
    """Normalized retrieval result independent of vector-store libraries."""

    document_id: str
    title: str
    text: str
    score: float | None = None
    uri: str | None = None


class Retriever(Protocol):
    """Minimal retrieval interface consumed by the graph."""

    async def search(self, query: str, *, limit: int) -> list[RetrievedDocument]:
        """Return ranked documents for a natural-language query."""


class NullRetriever:
    """Retriever used when Qdrant is not configured."""

    async def search(self, query: str, *, limit: int) -> list[RetrievedDocument]:
        del query, limit
        return []


class LlamaIndexQdrantRetriever:
    """Lazy LlamaIndex adapter over an existing Qdrant collection.

    Construction does not contact Qdrant. This keeps the service live when
    retrieval is optional; a failed query simply becomes an ungrounded turn.
    """

    def __init__(
        self,
        *,
        qdrant_url: str,
        collection: str,
        qdrant_api_key: str | None,
        embedding_model: str,
        embedding_api_base: str,
        embedding_api_key: str,
    ) -> None:
        self._qdrant_url = qdrant_url
        self._collection = collection
        self._qdrant_api_key = qdrant_api_key
        self._embedding_model = embedding_model
        self._embedding_api_base = embedding_api_base
        self._embedding_api_key = embedding_api_key
        self._retrievers: dict[int, Any] = {}
        self._lock = asyncio.Lock()

    async def search(self, query: str, *, limit: int) -> list[RetrievedDocument]:
        retriever = await self._get_retriever(limit)
        nodes = await asyncio.to_thread(retriever.retrieve, query)
        documents: list[RetrievedDocument] = []
        for position, node_with_score in enumerate(nodes):
            node = getattr(node_with_score, "node", node_with_score)
            metadata = dict(getattr(node, "metadata", {}) or {})
            get_content = getattr(node, "get_content", None)
            text = str(get_content() if callable(get_content) else getattr(node, "text", ""))
            document_id = str(
                metadata.get("document_id")
                or metadata.get("id")
                or getattr(node, "node_id", f"qdrant-{position}")
            )
            documents.append(
                RetrievedDocument(
                    document_id=document_id,
                    title=str(metadata.get("title", document_id)),
                    text=text,
                    score=getattr(node_with_score, "score", None),
                    uri=metadata.get("uri") or metadata.get("url"),
                )
            )
        return documents

    async def _get_retriever(self, limit: int) -> Any:
        if limit in self._retrievers:
            return self._retrievers[limit]
        async with self._lock:
            if limit not in self._retrievers:
                self._retrievers[limit] = await asyncio.to_thread(self._build_retriever, limit)
            return self._retrievers[limit]

    def _build_retriever(self, limit: int) -> Any:
        from llama_index.core import VectorStoreIndex
        from llama_index.embeddings.openai import OpenAIEmbedding
        from llama_index.vector_stores.qdrant import QdrantVectorStore
        from qdrant_client import QdrantClient

        client = QdrantClient(url=self._qdrant_url, api_key=self._qdrant_api_key)
        vector_store = QdrantVectorStore(client=client, collection_name=self._collection)
        embedding = OpenAIEmbedding(
            model=self._embedding_model,
            api_base=self._embedding_api_base,
            api_key=self._embedding_api_key,
        )
        index = VectorStoreIndex.from_vector_store(vector_store, embed_model=embedding)
        return index.as_retriever(similarity_top_k=limit)
