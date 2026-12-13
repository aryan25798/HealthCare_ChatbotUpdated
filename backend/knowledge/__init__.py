"""Versioned, access-controlled Hospital Knowledge Store and scoped retriever."""

from backend.knowledge.hospital_kb import (
    KNOWLEDGE_BASE_VERSION,
    KnowledgeDocument,
    RetrievedKnowledge,
    retrieve_knowledge,
)

__all__ = [
    "KNOWLEDGE_BASE_VERSION",
    "KnowledgeDocument",
    "RetrievedKnowledge",
    "retrieve_knowledge",
]
