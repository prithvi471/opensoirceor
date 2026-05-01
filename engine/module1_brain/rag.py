"""
Aegis PM — RAG Knowledge Engine (v2)
pm-ai-engine/engine/module1_brain/rag.py

Production-grade hybrid retrieval with:
- Semantic chunking on markdown headers (not word-count)
- Metadata tagging per chunk (source, part, section, customer profiles)
- Reciprocal Rank Fusion for hybrid BM25 + vector merge
- Cross-encoder re-ranking for precision
- Proper BM25 tokenization (stemming, stopwords, punctuation)
- Stale index detection via corpus hashing
- .txt and .md file support
- Relevance thresholding
- Batched encoding for memory safety
"""

import os
import re
import hashlib
import json
import logging
from typing import Optional
from functools import lru_cache

import numpy as np
import chromadb
from rank_bm25 import BM25Okapi
from sentence_transformers import SentenceTransformer, CrossEncoder

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────

CONFIG = {
    # Model choices
    "embedding_model": "BAAI/bge-base-en-v1.5",        # 768-dim, SOTA retrieval
    "cross_encoder_model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
    
    # Chunking
    "max_chunk_words": 500,          # Max words per chunk (only for oversized sections)
    "chunk_overlap_words": 75,       # Overlap when splitting oversized sections
    
    # Search
    "default_k": 5,                  # Default results to return
    "retrieval_candidates": 15,      # Candidates before re-ranking (retrieve more, re-rank down)
    "rrf_k": 60,                     # RRF constant (standard value)
    "relevance_threshold": 0.25,     # Min cross-encoder score to include result
    
    # Paths
    "knowledge_folder": "data/pm_knowledge",
    "chroma_path": "./chroma_db",
    "hash_file": "./chroma_db/.corpus_hash",
    
    # Encoding
    "encode_batch_size": 64,
    
    # Query
    "max_query_length": 500,         # Max chars for search query (security)
}

# ──────────────────────────────────────────────
# Stop words for BM25 tokenization
# ──────────────────────────────────────────────

STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "need", "dare", "ought",
    "used", "to", "of", "in", "for", "on", "with", "at", "by", "from",
    "as", "into", "through", "during", "before", "after", "above", "below",
    "between", "out", "off", "over", "under", "again", "further", "then",
    "once", "here", "there", "when", "where", "why", "how", "all", "each",
    "every", "both", "few", "more", "most", "other", "some", "such", "no",
    "nor", "not", "only", "own", "same", "so", "than", "too", "very",
    "just", "because", "but", "and", "or", "if", "while", "about", "up",
    "it", "its", "this", "that", "these", "those", "i", "me", "my",
    "we", "our", "you", "your", "he", "him", "his", "she", "her",
    "they", "them", "their", "what", "which", "who", "whom",
})

# ──────────────────────────────────────────────
# Customer profile mapping for metadata tagging
# ──────────────────────────────────────────────

# Maps part numbers in agile_scrum.txt to customer profiles
AGILE_PROFILE_MAP = {
    # Parts 1-10: universal
    **{i: ["all"] for i in range(1, 11)},
    # Parts 11-14: enterprise IT services
    11: ["it_services", "enterprise"],
    12: ["it_services", "enterprise", "distributed"],
    13: ["enterprise", "regulated", "it_services"],
    14: ["enterprise", "hybrid", "it_services"],
    # Part 15: startup
    15: ["startup"],
    # Parts 16-18: cross-cutting
    16: ["all"], 17: ["all"], 18: ["all"],
    # Part 19: financial services
    19: ["financial_services"],
    # Part 20: Big Tech
    20: ["big_tech"],
    # Parts 21-24: cross-cutting advanced
    21: ["all"], 22: ["all"], 23: ["all"], 24: ["all"],
    # Parts 25-26: coaching / meta
    25: ["all", "coaching"], 26: ["all", "meta"],
    # Part 27: routing
    27: ["routing"],
}

# Source file to content type mapping
FILE_CONTENT_TYPE = {
    "frameworks.txt": "framework",
    "pm_frameworks_reference.md": "framework",
    "agile_scrum.txt": "agile_operations",
    "prd_templates.txt": "prd_template",
}


# ──────────────────────────────────────────────
# Text Processing Utilities
# ──────────────────────────────────────────────

def tokenize_for_bm25(text: str) -> list[str]:
    """
    Proper BM25 tokenization:
    - lowercase
    - remove punctuation
    - remove stop words
    - basic stemming (suffix stripping)
    """
    text = text.lower()
    # Remove punctuation (keep alphanumeric and spaces)
    text = re.sub(r'[^a-z0-9\s]', ' ', text)
    tokens = text.split()
    # Remove stop words
    tokens = [t for t in tokens if t not in STOP_WORDS and len(t) > 1]
    # Basic suffix stemming (lightweight — avoids nltk dependency)
    stemmed = []
    for t in tokens:
        if t.endswith("ing") and len(t) > 5:
            t = t[:-3]
        elif t.endswith("tion") and len(t) > 6:
            t = t[:-4]
        elif t.endswith("ness") and len(t) > 6:
            t = t[:-4]
        elif t.endswith("ment") and len(t) > 6:
            t = t[:-4]
        elif t.endswith("ly") and len(t) > 4:
            t = t[:-2]
        elif t.endswith("ed") and len(t) > 4:
            t = t[:-2]
        elif t.endswith("es") and len(t) > 4:
            t = t[:-2]
        elif t.endswith("s") and len(t) > 3 and not t.endswith("ss"):
            t = t[:-1]
        stemmed.append(t)
    return stemmed


def compute_corpus_hash(folder: str) -> str:
    """Hash all knowledge files to detect changes."""
    hasher = hashlib.sha256()
    for filename in sorted(os.listdir(folder)):
        if filename.endswith((".txt", ".md")):
            filepath = os.path.join(folder, filename)
            with open(filepath, "rb") as f:
                hasher.update(f.read())
    return hasher.hexdigest()


# ──────────────────────────────────────────────
# Semantic Chunking
# ──────────────────────────────────────────────

def chunk_by_headers(text: str, source_file: str, max_words: int = 500, overlap_words: int = 75, min_words: int = 30) -> list[dict]:
    """
    Chunk text on markdown headers (# and ##).
    Each chunk is a self-contained section with metadata.
    Oversized sections are split with word-based fallback.
    Tiny chunks (<min_words) are merged into the next chunk.
    
    Returns list of dicts:
    {
        "text": str,
        "source_file": str,
        "part_number": int or None,
        "section_title": str,
        "customer_profiles": list[str],
        "content_type": str,
    }
    """
    raw_chunks = []
    content_type = FILE_CONTENT_TYPE.get(source_file, "general")
    
    # Split on ## headers (keep the header with the section)
    # Pattern: split before any line starting with # or ##
    sections = re.split(r'\n(?=#{1,2}\s)', text)
    
    current_part = None
    
    for section in sections:
        section = section.strip()
        if not section:
            continue
        
        # Detect part number from "# Part N:" headers
        part_match = re.match(r'^#\s*Part\s*(\d+)', section)
        if part_match:
            current_part = int(part_match.group(1))
        
        # Detect section title from ## headers
        title_match = re.match(r'^#{1,2}\s*(.+?)(?:\n|$)', section)
        section_title = title_match.group(1).strip() if title_match else "Untitled"
        
        # Determine customer profiles
        if source_file == "agile_scrum.txt" and current_part:
            profiles = AGILE_PROFILE_MAP.get(current_part, ["all"])
        else:
            profiles = ["all"]
        
        # Check if section exceeds max words
        words = section.split()
        if len(words) <= max_words:
            raw_chunks.append({
                "text": section,
                "source_file": source_file,
                "part_number": current_part,
                "section_title": section_title,
                "customer_profiles": profiles,
                "content_type": content_type,
            })
        else:
            # Split oversized section with overlap (preserve header in each sub-chunk)
            header_line = section.split('\n')[0] if title_match else ""
            i = 0
            sub_idx = 0
            while i < len(words):
                sub_chunk_words = words[i:i + max_words]
                sub_text = " ".join(sub_chunk_words)
                
                # Prepend header context to sub-chunks after the first
                if sub_idx > 0 and header_line:
                    sub_text = f"{header_line}\n(continued)\n{sub_text}"
                
                raw_chunks.append({
                    "text": sub_text,
                    "source_file": source_file,
                    "part_number": current_part,
                    "section_title": f"{section_title} (part {sub_idx + 1})" if sub_idx > 0 else section_title,
                    "customer_profiles": profiles,
                    "content_type": content_type,
                })
                i += max_words - overlap_words
                sub_idx += 1
    
    # ── Post-process: merge tiny chunks into next chunk ──
    # Bare "# Part N:" headers become 4-word chunks — merge them forward
    # so the Part header context is preserved with its first section
    chunks = []
    pending_prefix = None  # Tiny chunk text waiting to be merged
    pending_meta = None    # Metadata from the tiny chunk (for part_number tracking)
    
    for chunk in raw_chunks:
        word_count = len(chunk["text"].split())
        
        if word_count < min_words:
            # This chunk is too small — save it to merge with the next chunk
            if pending_prefix:
                # Already have a pending prefix — stack them
                pending_prefix = pending_prefix + "\n\n" + chunk["text"]
            else:
                pending_prefix = chunk["text"]
            pending_meta = chunk  # Track metadata (especially part_number)
        else:
            if pending_prefix:
                # Merge the pending tiny chunk as a prefix to this chunk
                chunk["text"] = pending_prefix + "\n\n" + chunk["text"]
                # Inherit part_number from the prefix if the current chunk doesn't have one
                if pending_meta and pending_meta.get("part_number") and not chunk.get("part_number"):
                    chunk["part_number"] = pending_meta["part_number"]
                    chunk["customer_profiles"] = pending_meta["customer_profiles"]
                pending_prefix = None
                pending_meta = None
            chunks.append(chunk)
    
    # If the last chunk(s) were tiny, append to the last real chunk
    if pending_prefix and chunks:
        chunks[-1]["text"] = chunks[-1]["text"] + "\n\n" + pending_prefix
    elif pending_prefix:
        # Edge case: entire file is tiny chunks (shouldn't happen)
        chunks.append({
            "text": pending_prefix,
            "source_file": source_file,
            "part_number": current_part,
            "section_title": "Merged content",
            "customer_profiles": ["all"],
            "content_type": content_type,
        })
    
    return chunks


# ──────────────────────────────────────────────
# Main Knowledge Base Class
# ──────────────────────────────────────────────

class PMKnowledgeBase:
    """
    Production-grade PM knowledge retrieval engine.
    
    Hybrid BM25 + vector search with:
    - Semantic chunking on markdown headers
    - Metadata-based filtering by customer profile
    - Reciprocal Rank Fusion for result merging
    - Cross-encoder re-ranking for precision
    - Stale index detection
    """
    
    def __init__(self, config: dict = None):
        self.config = config or CONFIG
        logger.info("🔧 Initializing PM Knowledge Base...")
        
        # Load models
        logger.info(f"  Loading embedding model: {self.config['embedding_model']}")
        self.embed_model = SentenceTransformer(self.config["embedding_model"])
        
        logger.info(f"  Loading re-ranker: {self.config['cross_encoder_model']}")
        self.reranker = CrossEncoder(self.config["cross_encoder_model"])
        
        # ChromaDB
        self.chroma_client = chromadb.PersistentClient(path=self.config["chroma_path"])
        self.collection = self.chroma_client.get_or_create_collection(
            name="pm_knowledge",
            metadata={"hnsw:space": "cosine"}  # Cosine similarity for normalized embeddings
        )
        
        # Load and process corpus
        self.chunk_data = self._load_knowledge()  # List of dicts with text + metadata
        self.chunk_texts = [c["text"] for c in self.chunk_data]
        
        # Build BM25 index with proper tokenization
        tokenized = [tokenize_for_bm25(c["text"]) for c in self.chunk_data]
        self.bm25 = BM25Okapi(tokenized)
        
        # Index into ChromaDB if needed (stale detection)
        self._ensure_index_current()
        
        logger.info(f"✅ Knowledge base ready → {len(self.chunk_data)} chunks from {self._count_files()} files")
    
    def _count_files(self) -> int:
        """Count loaded knowledge files."""
        return len(set(c["source_file"] for c in self.chunk_data))
    
    def _load_knowledge(self) -> list[dict]:
        """Load all .txt and .md files from pm_knowledge folder with semantic chunking."""
        folder = self.config["knowledge_folder"]
        all_chunks = []
        
        if not os.path.exists(folder):
            logger.warning(f"⚠️ Knowledge folder not found: {folder}")
            return all_chunks
        
        for filename in sorted(os.listdir(folder)):
            if not filename.endswith((".txt", ".md")):
                continue
            
            filepath = os.path.join(folder, filename)
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    text = f.read()
            except Exception as e:
                logger.error(f"❌ Failed to read {filename}: {e}")
                continue
            
            chunks = chunk_by_headers(
                text,
                source_file=filename,
                max_words=self.config["max_chunk_words"],
                overlap_words=self.config["chunk_overlap_words"],
            )
            all_chunks.extend(chunks)
            logger.info(f"  📄 {filename} → {len(chunks)} chunks")
        
        return all_chunks
    
    def _ensure_index_current(self):
        """Re-index if corpus has changed since last indexing."""
        folder = self.config["knowledge_folder"]
        hash_file = self.config["hash_file"]
        
        current_hash = compute_corpus_hash(folder)
        
        # Check stored hash
        stored_hash = None
        if os.path.exists(hash_file):
            try:
                with open(hash_file, "r") as f:
                    stored_hash = f.read().strip()
            except Exception:
                pass
        
        if stored_hash == current_hash and self.collection.count() > 0:
            logger.info("  ✅ ChromaDB index is current (corpus unchanged)")
            return
        
        # Re-index
        logger.info("  📥 Re-indexing corpus into ChromaDB...")
        
        # Clear existing
        if self.collection.count() > 0:
            existing_ids = self.collection.get()["ids"]
            if existing_ids:
                self.collection.delete(ids=existing_ids)
        
        # Batch encode
        all_embeddings = []
        batch_size = self.config["encode_batch_size"]
        for i in range(0, len(self.chunk_texts), batch_size):
            batch = self.chunk_texts[i:i + batch_size]
            embeddings = self.embed_model.encode(batch, normalize_embeddings=True)
            all_embeddings.extend(embeddings.tolist())
            logger.info(f"    Encoded batch {i // batch_size + 1}/{(len(self.chunk_texts) - 1) // batch_size + 1}")
        
        # Prepare metadata for ChromaDB
        metadatas = []
        for chunk in self.chunk_data:
            metadatas.append({
                "source_file": chunk["source_file"],
                "part_number": chunk["part_number"] if chunk["part_number"] is not None else -1,
                "section_title": chunk["section_title"][:200],  # ChromaDB metadata value limits
                "customer_profiles": ",".join(chunk["customer_profiles"]),
                "content_type": chunk["content_type"],
            })
        
        # Add to ChromaDB
        self.collection.add(
            documents=self.chunk_texts,
            embeddings=all_embeddings,
            metadatas=metadatas,
            ids=[f"chunk_{i}" for i in range(len(self.chunk_texts))],
        )
        
        # Save hash
        os.makedirs(os.path.dirname(hash_file), exist_ok=True)
        with open(hash_file, "w") as f:
            f.write(current_hash)
        
        logger.info(f"  ✅ Indexed {len(self.chunk_texts)} chunks into ChromaDB")
    
    def search(
        self,
        query: str,
        k: int = None,
        customer_profile: Optional[str] = None,
    ) -> list[dict]:
        """
        Hybrid search with RRF merge and cross-encoder re-ranking.
        
        Args:
            query: Search query string
            k: Number of results to return (default from config)
            customer_profile: Optional filter — "it_services", "startup", 
                            "financial_services", "big_tech", or None for all
        
        Returns:
            List of dicts with keys: text, source_file, section_title, 
            part_number, customer_profiles, content_type, score
        """
        k = k or self.config["default_k"]
        candidates = self.config["retrieval_candidates"]
        
        # Input validation (security)
        query = query[:self.config["max_query_length"]].strip()
        if not query:
            return []
        
        # Sanitize for logging (prevent log injection)
        safe_query = query.replace("\n", " ").replace("\r", " ")[:100]
        
        try:
            # ── Step 1: Vector search via ChromaDB ──
            query_embedding = self.embed_model.encode(query, normalize_embeddings=True).tolist()
            
            # Build metadata filter for customer profile
            where_filter = None
            if customer_profile:
                where_filter = {
                    "$or": [
                        {"customer_profiles": {"$contains": customer_profile}},
                        {"customer_profiles": {"$contains": "all"}},
                    ]
                }
            
            n_results = min(candidates, self.collection.count())
            if n_results == 0:
                return []
            
            vector_results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                where=where_filter,
            )
            
            vector_docs = vector_results["documents"][0] if vector_results["documents"] else []
            vector_metadatas = vector_results["metadatas"][0] if vector_results["metadatas"] else []
            
            # ── Step 2: BM25 search ──
            tokens = tokenize_for_bm25(query)
            if tokens:
                bm25_scores = self.bm25.get_scores(tokens)
                
                # Apply profile filter to BM25 results
                if customer_profile:
                    for idx, chunk in enumerate(self.chunk_data):
                        if customer_profile not in chunk["customer_profiles"] and "all" not in chunk["customer_profiles"]:
                            bm25_scores[idx] = -1  # Exclude
                
                top_bm25_idx = np.argsort(bm25_scores)[::-1][:candidates]
                bm25_docs = [(self.chunk_texts[i], i) for i in top_bm25_idx if bm25_scores[i] > 0]
            else:
                bm25_docs = []
            
            # ── Step 3: Reciprocal Rank Fusion ──
            rrf_scores = {}  # doc_text -> score
            rrf_meta = {}    # doc_text -> metadata
            rrf_k = self.config["rrf_k"]
            
            # Score vector results
            for rank, (doc, meta) in enumerate(zip(vector_docs, vector_metadatas)):
                rrf_scores[doc] = rrf_scores.get(doc, 0) + 1.0 / (rrf_k + rank + 1)
                if doc not in rrf_meta:
                    rrf_meta[doc] = meta
            
            # Score BM25 results
            for rank, (doc, orig_idx) in enumerate(bm25_docs):
                rrf_scores[doc] = rrf_scores.get(doc, 0) + 1.0 / (rrf_k + rank + 1)
                if doc not in rrf_meta:
                    rrf_meta[doc] = {
                        "source_file": self.chunk_data[orig_idx]["source_file"],
                        "part_number": self.chunk_data[orig_idx]["part_number"] or -1,
                        "section_title": self.chunk_data[orig_idx]["section_title"],
                        "customer_profiles": ",".join(self.chunk_data[orig_idx]["customer_profiles"]),
                        "content_type": self.chunk_data[orig_idx]["content_type"],
                    }
            
            # Sort by RRF score
            sorted_docs = sorted(rrf_scores.keys(), key=lambda d: rrf_scores[d], reverse=True)
            
            # Take top candidates for re-ranking
            rerank_candidates = sorted_docs[:candidates]
            
            if not rerank_candidates:
                logger.info(f"🔍 Search: '{safe_query}' → 0 results")
                return []
            
            # ── Step 4: Cross-encoder re-ranking ──
            pairs = [(query, doc) for doc in rerank_candidates]
            ce_scores = self.reranker.predict(pairs)
            
            # Combine and filter
            results = []
            for doc, ce_score in zip(rerank_candidates, ce_scores):
                if ce_score < self.config["relevance_threshold"]:
                    continue
                
                meta = rrf_meta.get(doc, {})
                results.append({
                    "text": doc,
                    "source_file": meta.get("source_file", "unknown"),
                    "section_title": meta.get("section_title", ""),
                    "part_number": meta.get("part_number", -1),
                    "customer_profiles": meta.get("customer_profiles", "all").split(","),
                    "content_type": meta.get("content_type", "general"),
                    "score": float(ce_score),
                })
            
            # Sort by cross-encoder score (best first)
            results.sort(key=lambda x: x["score"], reverse=True)
            results = results[:k]
            
            logger.info(f"🔍 Search: '{safe_query}' → {len(results)} results (profile: {customer_profile or 'all'})")
            return results
        
        except Exception as e:
            logger.exception(f"❌ Search failed for query: '{safe_query}'")
            raise
    
    def search_simple(self, query: str, k: int = 5) -> list[str]:
        """
        Backward-compatible search returning just text strings.
        Drop-in replacement for the original search() method.
        """
        results = self.search(query, k=k)
        return [r["text"] for r in results]
    
    def get_stats(self) -> dict:
        """Return knowledge base statistics."""
        profile_counts = {}
        for chunk in self.chunk_data:
            for p in chunk["customer_profiles"]:
                profile_counts[p] = profile_counts.get(p, 0) + 1
        
        file_counts = {}
        for chunk in self.chunk_data:
            f = chunk["source_file"]
            file_counts[f] = file_counts.get(f, 0) + 1
        
        return {
            "total_chunks": len(self.chunk_data),
            "chromadb_count": self.collection.count(),
            "files": file_counts,
            "profiles": profile_counts,
            "embedding_model": self.config["embedding_model"],
            "reranker_model": self.config["cross_encoder_model"],
        }