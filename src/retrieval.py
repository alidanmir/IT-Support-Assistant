# Loads IT policies, creates embeddings, compares them with the user question,
# and returns the policy with the closest semantic match.

import hashlib
import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path

import numpy as np

from src.policy_documents import load_policy_documents

BASE_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_DB = BASE_DIR / "data" / "knowledge.sqlite3"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
CHROMA_COLLECTION_PREFIX = "it_support_knowledge_v2"
INDEX_SCHEMA_VERSION = 2
SYNTHETIC_FILE = BASE_DIR / "data" / "synthetic_troubleshooting.json"
EMBEDDING_MODEL = "text-embedding-3-small"
_embedding_status = {"embedding_mode": "fallback", "degraded": True, "reason": "not initialized"}

def load_policies():
    return load_policy_documents()

def _stable_id(source: str, text: str) -> str:
    return hashlib.sha256(f"{source}\n{text}".encode()).hexdigest()[:16]

def _chunks(text: str, size: int = 900, overlap: int = 120):
    words = text.split()
    step = max(1, size // 5 - overlap // 5)
    return [" ".join(words[i:i + size // 5]) for i in range(0, len(words), step)] or [text]

def load_documents():
    """Return policy and synthetic documents with explicit source provenance."""
    documents = []
    for policy in load_policies():
        documents.append({
            "document_id": policy["id"], "policy_id": policy["id"],
            "title": policy["title"], "source_filename": policy["source_filename"],
            "content": policy["content"], "source_type": "internal_policy",
            "last_updated": policy["last_updated"], "freshness": "dated", "pages": policy["pages"],
        })
    if SYNTHETIC_FILE.exists():
        documents.extend(json.loads(SYNTHETIC_FILE.read_text(encoding="utf-8")))
    return documents

def _document_chunks(doc):
    """Chunk each policy page independently; never manufacture cross-page evidence."""
    if doc.get("pages"):
        return [
            (chunk, page["page_number"], page["section"])
            for page in doc["pages"]
            for chunk in _chunks(page["content"])
        ]
    return [(chunk, None, None) for chunk in _chunks(doc["content"])]


def _ensure_index(client=None):
    # Upgrade legacy SQLite safely, including MCP subprocesses and local clones.
    if KNOWLEDGE_DB.exists():
        with sqlite3.connect(KNOWLEDGE_DB) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] == INDEX_SCHEMA_VERSION:
                return
    ingest_documents(client)


def _select_embedding_mode(client):
    if client is None:
        return "fallback", 64, "OpenAI client was not provided"
    try:
        probe = client.embeddings.create(model=EMBEDDING_MODEL, input="embedding mode probe")
        return "openai", len(probe.data[0].embedding), None
    except Exception as exc:
        return "fallback", 64, f"OpenAI embeddings unavailable: {type(exc).__name__}"

def get_embedding_status():
    return dict(_embedding_status)

def ingest_documents(client=None, root: Path | None = None):
    """Idempotently ingest Markdown/PDF/text documents into SQLite.

    ChromaDB is used when available and an embedding client is supplied; SQLite
    remains the authoritative full-document store and deterministic fallback.
    """
    root = root or BASE_DIR / "data" / "knowledge"
    docs = load_documents()
    if root.exists():
        from pypdf import PdfReader
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".md", ".txt", ".pdf"}:
                continue
            text = "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages) if path.suffix.lower() == ".pdf" else path.read_text(encoding="utf-8")
            docs.append({"document_id": _stable_id(path.name, text), "policy_id": None,
                         "title": path.stem, "source_filename": str(path.relative_to(root)),
                         "content": text, "source_type": "internal_document",
                         "last_updated": None, "freshness": "unknown"})
    mode, dimensions, reason = _select_embedding_mode(client)
    _embedding_status.update({"embedding_mode": mode, "degraded": mode != "openai", "reason": reason})
    KNOWLEDGE_DB.parent.mkdir(parents=True, exist_ok=True)
    chroma_collection = None
    try:
        import chromadb
        CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        chroma_collection = chromadb.PersistentClient(path=str(CHROMA_DIR)).get_or_create_collection(
            f"{CHROMA_COLLECTION_PREFIX}_{mode}", metadata={"hnsw:space": "cosine", "embedding_mode": mode, "embedding_model": EMBEDDING_MODEL if mode == "openai" else "fallback-hash-v1"})
    except (ImportError, RuntimeError):
        pass
    with sqlite3.connect(KNOWLEDGE_DB) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS documents (
          document_id TEXT PRIMARY KEY, policy_id TEXT, title TEXT NOT NULL,
          source_filename TEXT NOT NULL, content TEXT NOT NULL, source_type TEXT NOT NULL,
          last_updated TEXT, freshness TEXT NOT NULL, content_hash TEXT NOT NULL)""")
        db.execute("CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, document_id TEXT, text TEXT NOT NULL, embedding TEXT, page_number INTEGER, section TEXT)")
        columns = {row[1] for row in db.execute("PRAGMA table_info(chunks)")}
        if "page_number" not in columns:
            db.execute("ALTER TABLE chunks ADD COLUMN page_number INTEGER")
        if "section" not in columns:
            db.execute("ALTER TABLE chunks ADD COLUMN section TEXT")
        current = set()
        for doc in docs:
            current.add(doc["document_id"])
            digest = hashlib.sha256(doc["content"].encode()).hexdigest()
            db.execute("INSERT OR REPLACE INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (doc["document_id"], doc.get("policy_id"), doc["title"], doc["source_filename"], doc["content"], doc["source_type"], doc.get("last_updated"), doc.get("freshness", "unknown"), digest))
            db.execute("DELETE FROM chunks WHERE document_id=?", (doc["document_id"],))
            chunks = _document_chunks(doc)
            for i, (chunk, page, section) in enumerate(chunks):
                db.execute("INSERT INTO chunks (chunk_id, document_id, text, embedding, page_number, section) VALUES (?, ?, ?, ?, ?, ?)",
                           (f"{doc['document_id']}:{i}", doc["document_id"], chunk, None, page, section))
            if chroma_collection is not None:
                chunk_values = [chunk for chunk, _, _ in chunks]
                if mode == "openai":
                    response = client.embeddings.create(model=EMBEDDING_MODEL, input=chunk_values)
                    embeddings = [item.embedding for item in sorted(response.data, key=lambda item: item.index)]
                else:
                    embeddings = [_fallback_embedding(value, dimensions) for value in chunk_values]
                ids = [f"{doc['document_id']}:{i}" for i in range(len(chunk_values))]
                chroma_collection.delete(where={"document_id": doc["document_id"]})
                chroma_collection.upsert(ids=ids, documents=chunk_values,
                    embeddings=embeddings, metadatas=[
                        {"document_id": doc["document_id"], "title": doc["title"],
                         "source_filename": doc["source_filename"], "policy_id": doc.get("policy_id") or "",
                         "last_updated": doc.get("last_updated") or "unknown", "source_type": doc["source_type"],
                         "freshness": doc.get("freshness", "unknown"), "page_number": page or 0,
                         "section": section or ""}
                        for _, page, section in chunks])
        if current:
            placeholders = ",".join("?" for _ in current)
            db.execute(f"DELETE FROM chunks WHERE document_id NOT IN ({placeholders})", tuple(current))
            db.execute(f"DELETE FROM documents WHERE document_id NOT IN ({placeholders})", tuple(current))
        db.execute(f"PRAGMA user_version = {INDEX_SCHEMA_VERSION}")
        db.commit()
    return {"documents": len(docs), "database": str(KNOWLEDGE_DB), **get_embedding_status()}

_QUERY_STOP_WORDS = set(
    "a an the my our i we you it is are was were how can could should do does did "
    "to of in on for and or with after before not this that what which me about "
    "say tells tell company policy please".split()
)


def _query_terms(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _QUERY_STOP_WORDS


def _lexical_score(query, text):
    terms = _query_terms(query)
    words = _query_terms(text)
    return len(terms & words) / max(1, len(terms))


def _rank_chunks(query, rows, dense_scores, limit):
    """Fuse rare-term coverage and dense similarity over the authoritative rows.

    Exact distinctive matches can recover evidence absent from the dense top-k.
    Score is a ranking signal, not a calibrated probability of correctness.
    """
    terms = _query_terms(query)
    tokens = [_query_terms(row[1] + " " + (row[9] or "")) for row in rows]
    counts = Counter(term for words in tokens for term in terms & words)
    weights = {term: math.log(1 + (len(rows) + 1) / (1 + counts[term]))
               for term in terms}
    total = sum(weights.values()) or 1.0
    ranked = []
    for row, words in zip(rows, tokens):
        lexical = sum(weights[term] for term in terms & words) / total
        dense = dense_scores.get(row[10], 0.0)
        score = 0.65 * lexical + 0.35 * dense if dense_scores else lexical
        ranked.append((score, row))
    return sorted(ranked, key=lambda item: (-item[0], item[1][10]))[:limit]


def cosine_similarity(vector_a, vector_b):
    a = np.array(vector_a)
    b = np.array(vector_b)

    return np.dot(a, b) / (
        np.linalg.norm(a) * np.linalg.norm(b)
    )

def build_policy_index(client):
    policies = load_policies()
    records = [(policy, policy["title"] + "\n" + policy["content"]) for policy in policies]
    records.extend((page, page["content"]) for policy in policies for page in policy["pages"])
    try:
        result = client.embeddings.create(model=EMBEDDING_MODEL, input=[text for _, text in records])
        for item in result.data:
            records[item.index][0]["embedding"] = item.embedding
    except Exception:
        for record, text in records:
            record["embedding"] = _fallback_embedding(text)
    return policies


def _fallback_embedding(text, dimensions=64):
    vector = [0.0] * dimensions
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % dimensions] += 1.0
    return vector

def search_docs(query, client=None, limit=5):
    """Knowledge MCP search_docs-compatible result, with multiple evidence chunks."""
    _ensure_index(client)
    dense_scores = {}
    try:
        import chromadb
        mode, dimensions, reason = _select_embedding_mode(client)
        _embedding_status.update({"embedding_mode": mode, "degraded": mode != "openai", "reason": reason})
        collection = chromadb.PersistentClient(path=str(CHROMA_DIR)).get_or_create_collection(
            f"{CHROMA_COLLECTION_PREFIX}_{mode}", metadata={"hnsw:space": "cosine", "embedding_mode": mode})
        if collection.count():
            vector = (client.embeddings.create(model=EMBEDDING_MODEL, input=query).data[0].embedding
                      if mode == "openai" and client is not None else _fallback_embedding(query, dimensions))
            found = collection.query(query_embeddings=[vector],
                                     n_results=min(max(limit * 4, 20), collection.count()),
                                     include=["distances"])
            dense_scores = {chunk_id: min(1.0, max(0.0, 1.0 - float(distance)))
                            for chunk_id, distance in zip(found["ids"][0], found["distances"][0])}
    except Exception:
        _embedding_status.update({"embedding_mode": "fallback", "degraded": True,
                                  "reason": "Dense retrieval unavailable; using lexical retrieval"})
    with sqlite3.connect(KNOWLEDGE_DB) as db:
        rows = db.execute("""SELECT c.document_id,c.text,d.policy_id,d.title,d.source_filename,
                   d.last_updated,d.source_type,d.freshness,c.page_number,c.section,c.chunk_id FROM chunks c JOIN documents d ON d.document_id=c.document_id""").fetchall()
    scored = _rank_chunks(query, rows, dense_scores, limit)
    return [{"document_id": r[0], "policy_id": r[2], "title": r[3], "source_filename": r[4],
             "text": r[1], "similarity": round(float(score), 3), "last_updated": r[5],
             "source_type": r[6], "freshness": r[7], "page_number": r[8], "section": r[9]} for score, r in scored[:limit]]

def read_document(document_id):
    # Read the current authored PDF for policy documents, not a stale cached copy.
    for policy in load_policies():
        if policy["id"] == document_id:
            return {"document_id": document_id, "policy_id": document_id, "title": policy["title"],
                    "source_filename": policy["source_filename"], "content": policy["content"],
                    "last_updated": policy["last_updated"], "source_type": "internal_policy", "freshness": "dated",
                    "pages": policy["pages"]}
    _ensure_index()
    with sqlite3.connect(KNOWLEDGE_DB) as db:
        row = db.execute("SELECT document_id,policy_id,title,source_filename,content,last_updated,source_type,freshness FROM documents WHERE document_id=?", (document_id,)).fetchone()
    if not row:
        return {"error": "Document was not found."}
    return dict(zip(("document_id","policy_id","title","source_filename","content","last_updated","source_type","freshness"), row))


# Find the policy that best matches the query

def search_it_policy(client, policies, query):
    """
    Find the policy that is most semantically similar to the user's question.

    Parameters:
        client:
            OpenAI client used to create the query embedding.
        
        policies:
            Policy list returned by build_policy_index().
            Each policy should already contain an embedding.
        
        query:
            The user's natural-language question.

    Returns:
        A dictionary containing:
        - source_id
        - title
        - content
        - similarity score
    """

    # Embed the user question with the same model used for the policies.
    try:
        response = client.embeddings.create(model="text-embedding-3-small", input=query)
        query_embedding = response.data[0].embedding
    except Exception:
        dimensions = len(policies[0].get("embedding", [])) if policies else 64
        query_embedding = _fallback_embedding(query, dimensions or 64)

    # Rare terms (such as a specific procedure) carry more weight than boilerplate.
    terms = _query_terms(query)
    corpus = [_query_terms(page["content"]) for p in policies for page in p.get("pages", [])]
    weights = {term: math.log(1 + (len(corpus) + 1) / (1 + sum(term in words for words in corpus)))
               for term in terms}

    def coverage(text):
        return sum(weights[term] for term in terms & _query_terms(text)) / (sum(weights.values()) or 1)

    # Start with no match and keep the highest score we find.
    best_policy = None
    best_score = -float("inf")

    # Compare the query embedding with every policy embedding.
    for policy in policies:
        score = cosine_similarity(query_embedding, policy["embedding"]) if len(query_embedding) == len(policy["embedding"]) else 0.0
        # Deterministic lexical signal stabilizes the offline fallback and
        # complements embeddings for short, domain-specific policy questions.
        score = 0.35 * score + 0.65 * coverage(policy["title"] + " " + policy["content"])

        # Replace the current match when this policy scores higher.
        if score > best_score:
            best_score = score
            best_policy = policy


    # Handle the case where there are no policies to search.
    if best_policy is None:
        return {
            "error": "No policy document was found."
        }

    # Explicit policy IDs take precedence over ambiguous cross-policy keywords.
    query_lower = query.lower()
    explicit = next((p for p in policies if p["id"].lower() in query_lower), None)
    if explicit:
        best_policy = explicit
    else:
        keyword_policy = (("vpn", "IT-003"), ("password", "IT-002"), ("dock", "IT-001"), ("docking", "IT-001"))
        for keyword, policy_id in keyword_policy:
            if keyword in query_lower:
                best_policy = next((p for p in policies if p.get("id") == policy_id), best_policy)
                break

    def page_score(page):
        # The lexical score remains useful when an embedding service is unavailable.
        lexical = coverage(page["content"])
        embedding = page.get("embedding")
        semantic = float(cosine_similarity(query_embedding, embedding)) if embedding and len(embedding) == len(query_embedding) else 0.0
        return 0.65 * lexical + 0.35 * semantic

    pages = best_policy.get("pages", [])
    ranked = sorted(pages, key=page_score, reverse=True)
    # Specific page requests include the requested page, plus mandatory requirements
    # and the best supporting page. General questions receive the best three pages.
    requested = re.search(r"\bpage\s+(\d+)\b", query_lower)
    pinned = next((page for page in pages if requested and page["page_number"] == int(requested.group(1))), None)
    mandatory = next((page for page in pages if page["page_number"] == 1), None)
    chosen = []
    for page in [pinned, mandatory, *ranked]:
        if page and page not in chosen:
            chosen.append(page)
        if len(chosen) >= 3:
            break
    chosen.sort(key=lambda page: page["page_number"])
    results = [
        {"document_id": best_policy["id"], "policy_id": best_policy["id"], "title": best_policy["title"],
         "source_filename": best_policy["source_filename"], "page_number": page["page_number"],
         "section": page["section"], "text": page["content"], "source_type": "internal_policy",
         "last_updated": best_policy["last_updated"], "freshness": "dated", "similarity": round(page_score(page), 3)}
        for page in chosen
    ]
    return {
        "source_id": best_policy["id"], "title": best_policy["title"],
        "source_filename": best_policy.get("source_filename"),
        "content": "\n\n".join(f"Page {page['page_number']}: {page['content']}" for page in chosen) if chosen else best_policy["content"],
        "results": results, "last_updated": best_policy.get("last_updated"),
        "similarity": round(float(best_score), 3)
    }
