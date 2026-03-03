"""
KISWARM v4.9 — Module: Persistent Knowledge Memory
===================================================
Ensures knowledge is retained between sessions with:
  • Persistent vector storage (Qdrant or file-based fallback)
  • Automatic embedding generation
  • Knowledge persistence and recovery
  • Session state management

Supports both mem0 integration and standalone operation.
"""

from __future__ import annotations

import json
import hashlib
import logging
import os
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("sentinel.memory")

# ─────────────────────────────────────────────────────────────────────────────
# PATH CONFIGURATION
# ─────────────────────────────────────────────────────────────────────────────

KISWARM_DIR = Path(os.environ.get("KISWARM_HOME", Path.home() / "kiswarm"))
DATA_DIR = KISWARM_DIR / "data"
MEMORY_DIR = DATA_DIR / "memory"
VECTOR_DIR = DATA_DIR / "qdrant"
KNOWLEDGE_FILE = MEMORY_DIR / "knowledge.json"
SESSION_FILE = MEMORY_DIR / "session_state.json"

# Ensure directories exist
for d in [DATA_DIR, MEMORY_DIR, VECTOR_DIR]:
    d.mkdir(parents=True, exist_ok=True)


# ─────────────────────────────────────────────────────────────────────────────
# KNOWLEDGE ENTRY
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class KnowledgeEntry:
    """A single piece of knowledge with embedding."""
    id: str
    content: str
    source: str
    embedding: Optional[List[float]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    last_accessed: str = field(default_factory=lambda: datetime.now().isoformat())
    access_count: int = 0
    confidence: float = 1.0
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "KnowledgeEntry":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class SearchResult:
    """Result from a knowledge search."""
    entry: KnowledgeEntry
    score: float
    distance: float


# ─────────────────────────────────────────────────────────────────────────────
# EMBEDDING PROVIDER
# ─────────────────────────────────────────────────────────────────────────────

class EmbeddingProvider:
    """Provides embeddings using available methods."""

    def __init__(self):
        self._model = None
        self._method = "none"
        self._initialize()

    def _initialize(self):
        """Try to initialize the best available embedding method."""
        # Try sentence_transformers first (best quality)
        try:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer('all-MiniLM-L6-v2')
            self._method = "sentence_transformers"
            logger.info("EmbeddingProvider: Using sentence_transformers (all-MiniLM-L6-v2)")
            return
        except ImportError:
            logger.debug("sentence_transformers not available")
        except Exception as e:
            logger.warning(f"Failed to load sentence_transformers: {e}")

        # Try OpenAI embeddings
        try:
            import openai
            if os.environ.get("OPENAI_API_KEY"):
                self._model = openai
                self._method = "openai"
                logger.info("EmbeddingProvider: Using OpenAI embeddings")
                return
        except ImportError:
            pass

        # Fallback to simple hash-based embeddings
        self._method = "hash"
        logger.info("EmbeddingProvider: Using hash-based embeddings (fallback)")

    def embed(self, text: str) -> List[float]:
        """Generate embedding for text."""
        if self._method == "sentence_transformers":
            return self._model.encode(text).tolist()
        elif self._method == "openai":
            try:
                response = self._model.Embedding.create(
                    input=text,
                    model="text-embedding-ada-002"
                )
                return response['data'][0]['embedding']
            except Exception as e:
                logger.warning(f"OpenAI embedding failed: {e}")
                return self._hash_embed(text)
        else:
            return self._hash_embed(text)

    def _hash_embed(self, text: str, dim: int = 384) -> List[float]:
        """Generate deterministic hash-based embedding."""
        embedding = []
        for i in range(dim):
            chunk = f"{text}:{i}"
            h = hashlib.md5(chunk.encode()).hexdigest()
            val = int(h[:8], 16) / 0xFFFFFFFF
            embedding.append((val * 2) - 1)  # Normalize to [-1, 1]
        return embedding

    @property
    def available(self) -> bool:
        return self._method != "none"


# ─────────────────────────────────────────────────────────────────────────────
# PERSISTENT KNOWLEDGE MEMORY
# ─────────────────────────────────────────────────────────────────────────────

class PersistentKnowledgeMemory:
    """
    Persistent knowledge storage with vector search capabilities.
    
    Features:
      - Automatic persistence to disk
      - Vector embeddings for semantic search
      - Session state management
      - Recovery from crashes
      - Integration with mem0 (optional)
    """

    def __init__(self):
        self._entries: Dict[str, KnowledgeEntry] = {}
        self._embedder = EmbeddingProvider()
        self._qdrant_client = None
        self._mem0_client = None
        self._session_id = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._loaded = False

        # Initialize storage backends
        self._init_qdrant()
        self._init_mem0()
        
        # Load existing knowledge
        self._load()

    def _init_qdrant(self):
        """Initialize Qdrant client if available."""
        try:
            from qdrant_client import QdrantClient
            from qdrant_client.http import models
            
            self._qdrant_client = QdrantClient(path=str(VECTOR_DIR))
            
            # Create collection if not exists
            collections = self._qdrant_client.get_collections()
            collection_name = "kiswarm_knowledge"
            
            if collection_name not in [c.name for c in collections.collections]:
                self._qdrant_client.create_collection(
                    collection_name=collection_name,
                    vectors_config=models.VectorParams(
                        size=384,  # all-MiniLM-L6-v2 dimension
                        distance=models.Distance.COSINE
                    )
                )
            
            logger.info("PersistentKnowledgeMemory: Qdrant initialized")
            
        except ImportError:
            logger.info("PersistentKnowledgeMemory: Qdrant not available, using file storage")
        except Exception as e:
            logger.warning(f"PersistentKnowledgeMemory: Qdrant init failed: {e}")

    def _init_mem0(self):
        """Initialize mem0 client if available."""
        try:
            import mem0
            self._mem0_client = mem0.Memory()
            logger.info("PersistentKnowledgeMemory: mem0 initialized")
        except ImportError:
            logger.info("PersistentKnowledgeMemory: mem0 not available")
        except Exception as e:
            logger.warning(f"PersistentKnowledgeMemory: mem0 init failed: {e}")

    def _load(self):
        """Load existing knowledge from disk."""
        if self._loaded:
            return

        # Load from file
        if KNOWLEDGE_FILE.exists():
            try:
                data = json.loads(KNOWLEDGE_FILE.read_text())
                for entry_data in data.get("entries", []):
                    entry = KnowledgeEntry.from_dict(entry_data)
                    self._entries[entry.id] = entry
                logger.info(f"PersistentKnowledgeMemory: Loaded {len(self._entries)} entries")
            except Exception as e:
                logger.error(f"Failed to load knowledge file: {e}")

        # Load from Qdrant
        if self._qdrant_client:
            try:
                from qdrant_client.http import models
                result = self._qdrant_client.scroll(
                    collection_name="kiswarm_knowledge",
                    limit=10000
                )
                for point in result[0]:
                    if point.id not in self._entries:
                        entry = KnowledgeEntry(
                            id=str(point.id),
                            content=point.payload.get("content", ""),
                            source=point.payload.get("source", "qdrant"),
                            embedding=point.vector,
                            metadata=point.payload.get("metadata", {}),
                        )
                        self._entries[entry.id] = entry
                logger.info(f"PersistentKnowledgeMemory: Loaded from Qdrant, total: {len(self._entries)}")
            except Exception as e:
                logger.warning(f"Failed to load from Qdrant: {e}")

        self._loaded = True

    def _save(self):
        """Save knowledge to disk."""
        try:
            data = {
                "version": "4.9",
                "saved_at": datetime.now().isoformat(),
                "entries": [e.to_dict() for e in self._entries.values()]
            }
            
            # Write to temp file first
            temp_file = KNOWLEDGE_FILE.with_suffix(".tmp")
            temp_file.write_text(json.dumps(data, indent=2))
            temp_file.rename(KNOWLEDGE_FILE)
            
            logger.debug(f"PersistentKnowledgeMemory: Saved {len(self._entries)} entries")
            
        except Exception as e:
            logger.error(f"Failed to save knowledge: {e}")

    def store(self, content: str, source: str = "user", 
              metadata: Dict[str, Any] = None, 
              tags: List[str] = None) -> KnowledgeEntry:
        """Store new knowledge with automatic embedding."""
        # Generate ID
        entry_id = hashlib.sha256(
            f"{content}:{source}:{time.time()}".encode()
        ).hexdigest()[:16]
        
        # Generate embedding
        embedding = self._embedder.embed(content) if self._embedder.available else None
        
        # Create entry
        entry = KnowledgeEntry(
            id=entry_id,
            content=content,
            source=source,
            embedding=embedding,
            metadata=metadata or {},
            tags=tags or [],
        )
        
        # Store locally
        self._entries[entry_id] = entry
        
        # Store in Qdrant
        if self._qdrant_client and embedding:
            try:
                from qdrant_client.http import models
                self._qdrant_client.upsert(
                    collection_name="kiswarm_knowledge",
                    points=[
                        models.PointStruct(
                            id=entry_id,
                            vector=embedding,
                            payload={
                                "content": content,
                                "source": source,
                                "metadata": metadata or {},
                                "created_at": entry.created_at,
                            }
                        )
                    ]
                )
            except Exception as e:
                logger.warning(f"Failed to store in Qdrant: {e}")
        
        # Store in mem0
        if self._mem0_client:
            try:
                self._mem0_client.add(content, user_id="kiswarm")
            except Exception as e:
                logger.warning(f"Failed to store in mem0: {e}")
        
        # Persist to file
        self._save()
        
        logger.info(f"PersistentKnowledgeMemory: Stored entry {entry_id}")
        return entry

    def search(self, query: str, top_k: int = 5, 
               threshold: float = 0.0) -> List[SearchResult]:
        """Search for relevant knowledge."""
        results = []
        
        if not self._entries:
            return results
        
        # Get query embedding
        query_embedding = self._embedder.embed(query) if self._embedder.available else None
        
        if self._qdrant_client and query_embedding:
            # Use Qdrant for vector search
            try:
                from qdrant_client.http import models
                search_result = self._qdrant_client.search(
                    collection_name="kiswarm_knowledge",
                    query_vector=query_embedding,
                    limit=top_k,
                    score_threshold=threshold
                )
                for hit in search_result:
                    entry = KnowledgeEntry(
                        id=str(hit.id),
                        content=hit.payload.get("content", ""),
                        source=hit.payload.get("source", ""),
                        embedding=hit.vector,
                        metadata=hit.payload.get("metadata", {}),
                    )
                    results.append(SearchResult(
                        entry=entry,
                        score=hit.score,
                        distance=1 - hit.score
                    ))
                return results
            except Exception as e:
                logger.warning(f"Qdrant search failed: {e}")
        
        # Fallback to local search
        if query_embedding:
            # Vector similarity search
            for entry in self._entries.values():
                if entry.embedding:
                    score = self._cosine_similarity(query_embedding, entry.embedding)
                    if score >= threshold:
                        results.append(SearchResult(
                            entry=entry,
                            score=score,
                            distance=1 - score
                        ))
        else:
            # Simple text search
            query_lower = query.lower()
            for entry in self._entries.values():
                if query_lower in entry.content.lower():
                    results.append(SearchResult(
                        entry=entry,
                        score=0.5,
                        distance=0.5
                    ))
        
        # Sort by score and return top_k
        results.sort(key=lambda r: r.score, reverse=True)
        return results[:top_k]

    def _cosine_similarity(self, a: List[float], b: List[float]) -> float:
        """Calculate cosine similarity between two vectors."""
        if len(a) != len(b):
            return 0.0
        
        dot_product = sum(x * y for x, y in zip(a, b))
        norm_a = sum(x * x for x in a) ** 0.5
        norm_b = sum(x * x for x in b) ** 0.5
        
        if norm_a == 0 or norm_b == 0:
            return 0.0
        
        return dot_product / (norm_a * norm_b)

    def get(self, entry_id: str) -> Optional[KnowledgeEntry]:
        """Get a specific entry by ID."""
        entry = self._entries.get(entry_id)
        if entry:
            entry.last_accessed = datetime.now().isoformat()
            entry.access_count += 1
        return entry

    def delete(self, entry_id: str) -> bool:
        """Delete an entry."""
        if entry_id in self._entries:
            del self._entries[entry_id]
            
            # Delete from Qdrant
            if self._qdrant_client:
                try:
                    self._qdrant_client.delete(
                        collection_name="kiswarm_knowledge",
                        points_selector=[entry_id]
                    )
                except Exception as e:
                    logger.warning(f"Failed to delete from Qdrant: {e}")
            
            self._save()
            return True
        return False

    def clear(self):
        """Clear all knowledge."""
        self._entries.clear()
        
        if self._qdrant_client:
            try:
                self._qdrant_client.delete_collection("kiswarm_knowledge")
                self._init_qdrant()
            except Exception as e:
                logger.warning(f"Failed to clear Qdrant: {e}")
        
        self._save()

    def save_session_state(self, state: Dict[str, Any]):
        """Save session state for recovery."""
        state["session_id"] = self._session_id
        state["saved_at"] = datetime.now().isoformat()
        state["entry_count"] = len(self._entries)
        
        SESSION_FILE.write_text(json.dumps(state, indent=2))

    def load_session_state(self) -> Dict[str, Any]:
        """Load session state."""
        if SESSION_FILE.exists():
            try:
                return json.loads(SESSION_FILE.read_text())
            except Exception:
                pass
        return {}

    @property
    def entry_count(self) -> int:
        """Number of stored entries."""
        return len(self._entries)

    @property
    def has_embeddings(self) -> bool:
        """Check if embeddings are available."""
        return self._embedder.available

    @property
    def backend_info(self) -> Dict[str, Any]:
        """Information about storage backends."""
        return {
            "qdrant": self._qdrant_client is not None,
            "mem0": self._mem0_client is not None,
            "embedder": self._embedder._method,
            "entries": len(self._entries),
            "session_id": self._session_id,
        }


# ─────────────────────────────────────────────────────────────────────────────
# SINGLETON INSTANCE
# ─────────────────────────────────────────────────────────────────────────────

_memory_instance: Optional[PersistentKnowledgeMemory] = None


def get_memory() -> PersistentKnowledgeMemory:
    """Get singleton memory instance."""
    global _memory_instance
    if _memory_instance is None:
        _memory_instance = PersistentKnowledgeMemory()
    return _memory_instance


def store_knowledge(content: str, source: str = "user", 
                    metadata: Dict[str, Any] = None) -> KnowledgeEntry:
    """Store knowledge in the global memory."""
    return get_memory().store(content, source, metadata)


def search_knowledge(query: str, top_k: int = 5) -> List[SearchResult]:
    """Search knowledge in the global memory."""
    return get_memory().search(query, top_k)
