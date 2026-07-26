"""
FAQ answering — loads clinic markdown and uses Groq for generation.
No FAISS/sentence-transformers needed (simpler setup, works on Windows).
"""

from pathlib import Path

from langchain_groq import ChatGroq

from config import settings

_FAQ_PATH = Path(__file__).resolve().parent.parent / "rag" / "knowledge_base" / "clinic_faq.md"
_faq_content: str | None = None
_llm = None


def _get_faq_content() -> str:
    global _faq_content
    if _faq_content is None:
        _faq_content = _FAQ_PATH.read_text(encoding="utf-8")
    return _faq_content


def _get_llm():
    global _llm
    if _llm is None:
        _llm = ChatGroq(
            model=settings.LLM_MODEL,
            api_key=settings.GROQ_API_KEY,
            temperature=0,
        )
    return _llm


def handle_answer_faq(args: dict) -> dict:
    query = args["query"]
    context = _get_faq_content()

    prompt = (
        "You are a clinic receptionist. Answer the question using only the FAQ below. "
        "Keep the answer brief and conversational (it will be spoken aloud). "
        "If the FAQ does not contain the answer, say you are not sure and offer "
        "to transfer the caller to a staff member.\n\n"
        f"FAQ:\n{context}\n\nQuestion: {query}"
    )

    response = _get_llm().invoke(prompt)
    return {"answer": response.content}
