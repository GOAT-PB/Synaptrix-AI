"""Use alongside vector_store.py. The existing Qdrant collection is reused."""
import argparse
import re
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from rag import normalize, retrieve, answer, read_chunks, DEFAULT_DOCS, ROOT
from vector_store import Client, QdrantClient, STORE, ID_PATTERN, index_documents, search


def combine(question, semantic, chunks, tfidf, matrix):
    """Keep semantic results and add lexical evidence, including an optional case clue."""
    lexical = retrieve(question, chunks, tfidf, matrix)
    if ID_PATTERN.search(question):
        return list(dict.fromkeys(semantic + lexical))[:3]
    addresses = re.findall(r"[\w.+%-]+@[\w.-]+\.\w+", question)
    mixed = any(any(c.isupper() for c in a) and any(c.islower() for c in a)
                for a in addresses)
    clue = []
    if mixed and re.search(r"log\s*in|sign[ -]?in|authenticat", question, re.I):
        # This suggests a policy to look up, not the cause of the failure.
        clue = retrieve("email addresses letter case case-insensitive capitalize address",
                        chunks, tfidf, matrix)[:1]
    ranked = clue + semantic[:1] + lexical[:1] + semantic[1:] + lexical[1:]
    return list(dict.fromkeys(ranked))[:4]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--search", action="store_true", help="Show excerpts without Qwen3")
    parser.add_argument("--docs", type=Path)
    parser.add_argument("question", nargs="?")
    args = parser.parse_args()
    folder = args.docs or (DEFAULT_DOCS if DEFAULT_DOCS.is_dir() else ROOT / "company_docs")
    chunks = read_chunks(folder)
    tfidf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    matrix = tfidf.fit_transform(normalize(text) for _, _, text in chunks)
    client = Client(host="http://localhost:11434", timeout=180)
    STORE.mkdir(exist_ok=True)
    if not (STORE / ".gitignore").exists():
        (STORE / ".gitignore").write_text("*\n", encoding="utf-8")
    db = QdrantClient(path=str(STORE))
    try:
        name = index_documents(db, client, chunks)
        while True:
            question = (args.question or input("\nAsk BugLab (/bye to quit): ")).strip()
            if question.lower() in ("", "/bye", "exit", "quit"):
                break
            semantic = search(db, client, name, question)
            hits = combine(question, semantic, chunks, tfidf, matrix)
            if not hits:
                print("No matching passage found.")
            for i, (file, page, text) in enumerate(hits, 1):
                print(f"[{i}] {file} | page {page}")
                if args.search:
                    print(text)
            if hits and not args.search:
                print("Waiting for local Qwen3...", flush=True)
                print(answer(question + "\nState relevant policy IDs when present. "
                             "Separate expected behaviour from possible causes. "
                             "A login failure alone does not prove its cause.", hits))
            if args.question:
                break
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
