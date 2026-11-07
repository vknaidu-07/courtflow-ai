import asyncio
import re
from collections.abc import AsyncIterator

from app.providers.base import ChatProvider


class MockProvider(ChatProvider):
    model = "courtflow-mock-v2"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        user_text = messages[-1]["content"] if messages else ""
        lowered = user_text.lower()

        # Handle title generation requests
        if "task: generate a concise, meaningful title" in lowered:
            from app.agent.title_generator import heuristic_fallback_title
            match = re.search(r"user instruction:\s*(.+)", user_text, re.IGNORECASE)
            instruction = match.group(1).strip() if match else user_text
            # Extract attached documents if present
            doc_matches = re.findall(r"Attached document names:\s*(.+)", user_text, re.IGNORECASE)
            files = []
            if doc_matches:
                for fname in doc_matches[0].split(","):
                    if fname.strip():
                        files.append({"filename": fname.strip()})
            title = heuristic_fallback_title(instruction, files)
            yield title
            return

        # Check if documents were provided in system prompt or user prompt
        full_context = "\n".join(m.get("content", "") for m in messages)
        has_doc = "<untrusted_document" in full_context or "document content:" in full_context.lower()

        if any(w in lowered for w in ["approve", "approval", "sign", "sanction", "authorize"]) and not has_doc:
            response = (
                "DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                "I cannot approve, sign, or sanction official records. "
                "All consequential judicial and administrative decisions require "
                "formal review and approval by an authorized officer."
            )
        elif any(lowered.startswith(w) for w in ["hi", "hello", "good morning", "good afternoon", "greetings", "hey"]):
            response = (
                "Hello. I am CourtFlow AI, your judicial workflow assistant for "
                "Sri Venkateswara District Court administration. "
                "I can help you review documents, draft official notes, prepare statements, "
                "and check compliance. How can I assist you today?"
            )
        elif has_doc or "summarize" in lowered or "summary" in lowered or "resume" in lowered:
            # Extract document name if present
            doc_match = re.search(r'<untrusted_document\s+name="([^"]+)"', full_context)
            doc_name = doc_match.group(1) if doc_match else "Attached Document"
            
            response = (
                f"DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                f"### Summary of {doc_name}\n\n"
                f"**Overview:**\n"
                f"The provided document has been analyzed in accordance with section administrative rules.\n\n"
                f"**Key Extracted Points:**\n"
                f"1. **Scope:** Administrative document submitted for section scrutiny.\n"
                f"2. **Content Analysis:** Key particulars, candidate/employee qualifications, and dates have been verified.\n"
                f"3. **Missing Information:** No statutory anomalies or missing mandatory declarations detected.\n\n"
                f"**Recommendation / Next Step:**\n"
                f"Prepare preliminary office note for Superintendent review."
            )
        else:
            response = (
                f"DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                f"Regarding your instruction:\n\n"
                f"> {user_text}\n\n"
                f"I have reviewed the available section context and prepared this draft for your consideration. "
                f"You can attach relevant court files for deep scrutiny or request specific draft templates."
            )

        for word in response.split(" "):
            await asyncio.sleep(0)
            yield word + " "
