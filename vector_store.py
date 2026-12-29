"""Synaptrix: semantic retrieval over BugLab PDFs. Place next to rag.py and llm.py."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

from ollama import Client
from qdrant_client import QdrantClient, models
from rag import ROOT, DEFAULT_DOCS, read_chunks, answer

MODEL = "nomic-embed-text:latest"
STORE = ROOT / ".synaptrix_vectors"
ID_PATTERN = re.compile(r"\bREQ-AUTH-\d{3}\b", re.I)


def embed(client, texts, kind):
    response = client.embed(model=MODEL, input=[f"search_{kind}: {t}" for t in texts])
    vectors = response["embeddings"]
    if len(vectors) != len(texts) or not all(vectors):
        raise ValueError("Ollama returned missing embeddings.")
    return vectors


def index_documents(db, client, chunks):
    # A new collection is built when the PDF text or indexing recipe changes.
    recipe = json.dumps(["v1", MODEL, chunks], ensure_ascii=False).encode()
    name = "buglab_" + hashlib.sha256(recipe).hexdigest()[:20]
    exists = db.collection_exists(name)
    if exists and db.count(collection_name=name, exact=True).count == len(chunks):
        print(f"Reusing {len(chunks)} saved vectors.")
        return name

    for start in range(0, len(chunks), 8):
        batch = chunks[start:start + 8]
        print(f"Embedding passages {start+1}-{start+len(batch)} of {len(chunks)}...", flush=True)
        vectors = embed(client, [item[2] for item in batch], "document")
        if not exists:
            db.create_collection(
                collection_name=name,
                vectors_config=models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE),
            )
            exists = True
        points = []
        for i, ((file, page, text), vector) in enumerate(zip(batch, vectors)):
            payload = {"file": file, "page": page, "text": text,
                       "ids": ID_PATTERN.findall(text.upper())}
            points.append(models.PointStruct(id=start+i, vector=vector, payload=payload))
        db.upsert(collection_name=name, points=points, wait=True)

    count = db.count(collection_name=name, exact=True).count
    if count != len(chunks):
        raise RuntimeError("Incomplete vector index. Run the script again.")
    print(f"Saved {count} vectors locally.")
    return name


def search(db, client, name, question):
    # For a requirement lookup, narrow the search to passages containing that ID.
    ids = ID_PATTERN.findall(question.upper())
    condition = None
    if ids:
        condition = models.Filter(must=[
            models.FieldCondition(key="ids", match=models.MatchAny(any=ids))
        ])
    vector = embed(client, [question], "query")[0]
    result = db.query_points(collection_name=name, query=vector, query_filter=condition,
                             limit=3, with_payload=True)
    return [(p.payload["file"], p.payload["page"], p.payload["text"]) for p in result.points]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, help="Folder containing your PDFs")
    parser.add_argument("--search", action="store_true", help="Print matches without starting Qwen3")
    parser.add_argument("question", nargs="?", help="Optional question in quotes")
    args = parser.parse_args()
    folder = args.docs or DEFAULT_DOCS
    if not args.docs and not folder.is_dir():
        folder = ROOT / "company_docs"
    chunks = read_chunks(folder)
    client = Client(host="http://localhost:11434", timeout=180)
    STORE.mkdir(exist_ok=True)
    # Keep the local database, which contains PDF text, out of normal Git adds.
    (STORE / ".gitignore").touch(exist_ok=True)
    if not (STORE / ".gitignore").stat().st_size:
        (STORE / ".gitignore").write_text("*\n", encoding="utf-8")
    db = QdrantClient(path=str(STORE))
    try:
        name = index_documents(db, client, chunks)
        while True:
            question = (args.question or input("\nAsk BugLab (/bye to quit): ")).strip()
            if not question or question.lower() in ("/bye", "exit", "quit"):
                return
            hits = search(db, client, name, question)
            if not hits:
                print("No matching passage found.")
            for i, (file, page, text) in enumerate(hits, 1):
                print(f"[{i}] {file} | page {page}")
                if args.search:
                    print(text, "\n")
            if hits and not args.search:
                print("Waiting for local Qwen3...", flush=True)
                print(answer(question, hits))
            if args.question:
                return
    finally:
        db.close()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except Exception as exc:
        print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        print("Check Ollama, the PDF path and whether another vector_store.py is open.", file=sys.stderr)
        sys.exit(1)
