"""Local TF-IDF retrieval. This is keyword TF-IDF, NOT vector embeddings and
NOT ChromaDB. It is labelled as such everywhere in the UI/docs."""
import math, re
from collections import Counter

def _tokens(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())

def chunk(text, size=800):
    text = (text or "").strip()
    return [text[i:i+size] for i in range(0, len(text), size)] or []

def search(db, query, collection_id=None, top_k=5):
    sql = "SELECT d.filename, d.content, c.name AS collection FROM documents d " \
          "JOIN knowledge_collections c ON c.id=d.collection_id"
    params = ()
    if collection_id:
        sql += " WHERE d.collection_id=?"; params = (collection_id,)
    docs = db.query(sql, params)
    chunks = []
    for d in docs:
        for i, ch in enumerate(chunk(d["content"])):
            chunks.append({"source": d["filename"], "collection": d["collection"],
                           "chunk": i, "text": ch})
    if not chunks or not query:
        return []
    q = Counter(_tokens(query))
    df = Counter()
    tokenized = []
    for ch in chunks:
        toks = Counter(_tokens(ch["text"])); tokenized.append(toks)
        for t in toks: df[t] += 1
    n = len(chunks)
    scored = []
    for ch, toks in zip(chunks, tokenized):
        score = 0.0
        for t, qc in q.items():
            if t in toks:
                idf = math.log((n + 1) / (df[t] + 1)) + 1
                score += qc * (1 + math.log(toks[t])) * idf
        if score > 0:
            scored.append({**ch, "score": round(score, 4), "method": "TF-IDF (keyword, not embeddings)"})
    return sorted(scored, key=lambda x: -x["score"])[:top_k]
