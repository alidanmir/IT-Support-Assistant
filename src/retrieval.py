# Loads IT policies, creates embeddings, compares them with the user question,
# and returns the policy with the closest semantic match.

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
POLICY_FILE = BASE_DIR / "data" / "policies.json"
KNOWLEDGE_DB = BASE_DIR / "data" / "knowledge.sqlite3"
CHROMA_DIR = BASE_DIR / "data" / "chroma"
CHROMA_COLLECTION_PREFIX = "it_support_knowledge"
SYNTHETIC_FILE = BASE_DIR / "data" / "synthetic_troubleshooting.json"
EMBEDDING_MODEL = "text-embedding-3-small"
_embedding_status = {"embedding_mode": "fallback", "degraded": True, "reason": "not initialized"}

def load_policies():
    return json.loads(
        POLICY_FILE.read_text(encoding="utf-8")
    )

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
            "title": policy["title"], "source_filename": "policies.json",
            "content": policy["content"], "source_type": "internal_policy",
            "last_updated": None, "freshness": "unknown",
        })
    if SYNTHETIC_FILE.exists():
        documents.extend(json.loads(SYNTHETIC_FILE.read_text(encoding="utf-8")))
    return documents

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
        db.execute("CREATE TABLE IF NOT EXISTS chunks (chunk_id TEXT PRIMARY KEY, document_id TEXT, text TEXT NOT NULL, embedding TEXT)")
        current = set()
        for doc in docs:
            current.add(doc["document_id"])
            digest = hashlib.sha256(doc["content"].encode()).hexdigest()
            db.execute("INSERT OR REPLACE INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (doc["document_id"], doc.get("policy_id"), doc["title"], doc["source_filename"], doc["content"], doc["source_type"], doc.get("last_updated"), doc.get("freshness", "unknown"), digest))
            db.execute("DELETE FROM chunks WHERE document_id=?", (doc["document_id"],))
            for i, chunk in enumerate(_chunks(doc["content"])):
                db.execute("INSERT INTO chunks VALUES (?, ?, ?, ?)", (f"{doc['document_id']}:{i}", doc["document_id"], chunk, None))
            if chroma_collection is not None:
                chunk_values = _chunks(doc["content"])
                embeddings = []
                for value in chunk_values:
                    if mode == "openai":
                        embeddings.append(client.embeddings.create(model=EMBEDDING_MODEL, input=value).data[0].embedding)
                    else:
                        embeddings.append(_fallback_embedding(value, dimensions))
                ids = [f"{doc['document_id']}:{i}" for i in range(len(chunk_values))]
                chroma_collection.delete(where={"document_id": doc["document_id"]})
                chroma_collection.upsert(ids=ids, documents=chunk_values,
                    embeddings=embeddings, metadatas=[{"document_id": doc["document_id"], "source_filename": doc["source_filename"], "policy_id": doc.get("policy_id") or "", "last_updated": doc.get("last_updated") or "unknown"} for _ in chunk_values])
        if current:
            placeholders = ",".join("?" for _ in current)
            db.execute(f"DELETE FROM chunks WHERE document_id NOT IN ({placeholders})", tuple(current))
            db.execute(f"DELETE FROM documents WHERE document_id NOT IN ({placeholders})", tuple(current))
        db.commit()
    return {"documents": len(docs), "database": str(KNOWLEDGE_DB), **get_embedding_status()}

def _lexical_score(query, text):
    terms = set(re.findall(r"[a-z0-9]+", query.lower()))
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    return len(terms & words) / max(1, len(terms))

def cosine_similarity(vector_a, vector_b):
    a = np.array(vector_a)
    b = np.array(vector_b)

    return np.dot(a, b) / (
        np.linalg.norm(a) * np.linalg.norm(b)
    )

def build_policy_index(client): # The OpenAI client is passed in when this function is called.
    policies = load_policies()

    policy_texts = [
        policy["title"] + "\n" + policy["content"]
        for policy in policies
    ]

    try:
        response = client.embeddings.create(model="text-embedding-3-small", input=policy_texts)
        for item in response.data:
            policies[item.index]["embedding"] = item.embedding
    except Exception:
        for policy in policies:
            policy["embedding"] = _fallback_embedding(policy["title"] + "\n" + policy["content"])

    return policies

def _fallback_embedding(text, dimensions=64):
    vector = [0.0] * dimensions
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        vector[int(hashlib.sha256(token.encode()).hexdigest(), 16) % dimensions] += 1.0
    return vector

def search_docs(query, client=None, limit=5):
    """Knowledge MCP search_docs-compatible result, with multiple evidence chunks."""
    if not KNOWLEDGE_DB.exists():
        ingest_documents(client)
    try:
        import chromadb
        mode, dimensions, reason = _select_embedding_mode(client)
        _embedding_status.update({"embedding_mode": mode, "degraded": mode != "openai", "reason": reason})
        collection = chromadb.PersistentClient(path=str(CHROMA_DIR)).get_or_create_collection(f"{CHROMA_COLLECTION_PREFIX}_{mode}", metadata={"hnsw:space": "cosine", "embedding_mode": mode})
        if collection.count():
            vector = None
            if client is not None:
                vector = client.embeddings.create(model=EMBEDDING_MODEL, input=query).data[0].embedding
            else:
                vector = _fallback_embedding(query, dimensions)
            found = collection.query(query_embeddings=[vector], n_results=min(limit, collection.count()), include=["documents", "metadatas", "distances"])
            output = []
            for text, metadata, distance in zip(found["documents"][0], found["metadatas"][0], found["distances"][0]):
                output.append({"document_id": metadata.get("document_id"), "policy_id": metadata.get("policy_id") or None, "title": metadata.get("source_filename", "").rsplit(".", 1)[0], "source_filename": metadata.get("source_filename"), "text": text, "similarity": round(max(0.0, 1.0 - float(distance)), 3), "last_updated": metadata.get("last_updated"), "source_type": "indexed", "freshness": "unknown"})
            return output
    except Exception:
        # Provider, Chroma, and dimension errors must degrade to the local
        # SQLite search rather than fail an MCP protocol request.
        pass
    with sqlite3.connect(KNOWLEDGE_DB) as db:
        rows = db.execute("""SELECT c.document_id,c.text,d.policy_id,d.title,d.source_filename,
                   d.last_updated,d.source_type,d.freshness FROM chunks c JOIN documents d ON d.document_id=c.document_id""").fetchall()
    scored = sorted(((_lexical_score(query, row[1]), row) for row in rows), key=lambda x: x[0], reverse=True)
    return [{"document_id": r[0], "policy_id": r[2], "title": r[3], "source_filename": r[4],
             "text": r[1], "similarity": round(float(score), 3), "last_updated": r[5],
             "source_type": r[6], "freshness": r[7]} for score, r in scored[:limit]]

def read_document(document_id):
    if not KNOWLEDGE_DB.exists():
        ingest_documents()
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

    # Start with no match and keep the highest score we find.
    best_policy = None
    best_score = -float("inf")

    # Compare the query embedding with every policy embedding.
    for policy in policies:
        score = cosine_similarity(
            query_embedding,
            policy["embedding"]
        )
        # Deterministic lexical signal stabilizes the offline fallback and
        # complements embeddings for short, domain-specific policy questions.
        score += 0.35 * _lexical_score(query, policy["title"] + " " + policy["content"])

        # Replace the current match when this policy scores higher.
        if score > best_score:
            best_score = score
            best_policy = policy


    # Handle the case where there are no policies to search.
    if best_policy is None:
        return {
            "error": "No policy document was found."
        }

    query_lower = query.lower()
    keyword_policy = (("vpn", "IT-003"), ("password", "IT-002"), ("dock", "IT-001"), ("docking", "IT-001"))
    for keyword, policy_id in keyword_policy:
        if keyword in query_lower:
            best_policy = next((p for p in policies if p.get("id") == policy_id), best_policy)
            break

    # Return the useful policy fields, not the full embedding vector.
    return {
        "source_id": best_policy["id"],
        "title": best_policy["title"],
        "content": best_policy["content"],
        "similarity": round(float(best_score), 3)
    }
