"""
Optional: build a FAISS index for larger knowledge bases.
For the default small FAQ, this is not required — faq.py reads the markdown directly.

Usage (only if you have many FAQ documents):
    python rag/build_index.py
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB_PATH = ROOT / "rag" / "knowledge_base"
INDEX_PATH = ROOT / "rag" / "faiss_index"


def build():
    try:
        from langchain.text_splitter import RecursiveCharacterTextSplitter
        from langchain_community.document_loaders import DirectoryLoader, TextLoader
        from langchain_community.embeddings import HuggingFaceEmbeddings
        from langchain_community.vectorstores import FAISS
    except ImportError as exc:
        raise SystemExit(
            "FAISS index build requires: pip install faiss-cpu sentence-transformers"
        ) from exc

    loader = DirectoryLoader(
        str(KB_PATH),
        glob="**/*.md",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
    )
    docs = loader.load()

    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=50)
    chunks = splitter.split_documents(docs)

    embeddings = HuggingFaceEmbeddings(model_name="sentence-transformers/all-MiniLM-L6-v2")
    store = FAISS.from_documents(chunks, embeddings)
    store.save_local(str(INDEX_PATH))
    print(f"Indexed {len(chunks)} chunks from {len(docs)} document(s) -> {INDEX_PATH}")


if __name__ == "__main__":
    build()
