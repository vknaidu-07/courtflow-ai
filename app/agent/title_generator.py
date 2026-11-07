from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

from app.providers.base import ChatProvider


CLEAN_PUNCT = re.compile(r'["\'`*_#~<>[\]{}()]')
WHITESPACE = re.compile(r"\s+")


def clean_title(raw: str) -> str:
    cleaned = CLEAN_PUNCT.sub("", raw).strip().strip(".:-–—")
    cleaned = WHITESPACE.sub(" ", cleaned).strip()
    # Remove leading labels like "Title: "
    if cleaned.lower().startswith("title:"):
        cleaned = cleaned[6:].strip()
    # Title-case words unless they are small connecting words or legal numerals
    words = cleaned.split()
    if not words:
        return ""
    if len(words) > 7:
        words = words[:7]
    result = " ".join(words)
    # Ensure reasonable length
    return result[:80]


def heuristic_fallback_title(
    instruction: str,
    attached_files: list[dict[str, Any]] | None = None,
) -> str:
    lowered = instruction.lower().strip()

    # Clean primary attachment name if available
    first_file_name = ""
    if attached_files and len(attached_files) > 0:
        base = Path(attached_files[0].get("filename", "")).stem
        base_clean = re.sub(r"[-_.]+", " ", base)
        first_file_name = " ".join(
            w.capitalize() for w in base_clean.split() if w.lower() not in {"v01", "sim", "emp002", "txt", "pdf", "docx"}
        ).strip()

    # Check common judicial admin intents
    if any(lowered.startswith(w) for w in ["hi", "hello", "good morning", "good afternoon", "hey", "greetings"]):
        return "General Inquiry"

    if "resume" in lowered or "cv" in lowered or "candidate" in lowered:
        return "Resume Summary"

    if "attendance" in lowered:
        if "report" in lowered or "monthly" in lowered:
            return "Monthly Attendance Report"
        return "Attendance Statement Scrutiny"

    if "leave" in lowered:
        if "compare" in lowered or "comparison" in lowered or "duplicate" in lowered:
            return "Leave Application Comparison"
        return "Leave Application Scrutiny"

    if "138" in lowered or "ni act" in lowered:
        return "Section 138 Judgment Research"

    if "memorandum" in lowered or "memo" in lowered:
        return "Office Memorandum Draft"

    if "salary" in lowered or "pay" in lowered or "payroll" in lowered:
        return "Salary Data Analysis"

    if "discrepanc" in lowered or "conflict" in lowered or "contradict" in lowered:
        return "Document Discrepancy Review"

    if "office note" in lowered or "draft note" in lowered:
        return "Draft Office Note"

    if "compare" in lowered or "comparison" in lowered:
        if first_file_name:
            return f"{first_file_name} Comparison"
        return "Document Comparison Review"

    if "summar" in lowered or "overview" in lowered:
        if first_file_name:
            return f"{first_file_name} Summary"
        return "Document Summary"

    if first_file_name:
        return f"{first_file_name} Scrutiny"

    # Default heuristic: clean first 4-5 words
    tokens = [w for w in re.sub(r"[^A-Za-z0-9\s]", " ", instruction).split() if len(w) > 1]
    if tokens:
        candidate = " ".join(t.capitalize() for t in tokens[:5])
        if len(candidate) >= 4:
            return candidate[:60]

    return "Administrative Inquiry"


class TitleGenerator:
    def __init__(self, provider: ChatProvider) -> None:
        self.provider = provider

    async def generate_title(
        self,
        instruction: str,
        attached_files: list[dict[str, Any]] | None = None,
    ) -> tuple[str, str]:
        """Generate a concise, professional 3-7 word conversation title.
        Returns: (title, status) where status is 'generated' or 'fallback'.
        """
        instruction_clean = instruction.strip()
        lowered = instruction_clean.lower()

        # For greeting-only messages without attachments, return sensible temporary title
        if any(lowered.startswith(w) for w in ["hi", "hello", "good morning", "good afternoon", "hey"]) and len(lowered.split()) <= 4:
            if not attached_files:
                return ("General Inquiry", "fallback")

        files_info = ""
        if attached_files:
            file_names = [f.get("filename", "") for f in attached_files if f.get("filename")]
            if file_names:
                files_info = f"Attached document names: {', '.join(file_names)}"

        prompt = (
            "You are an assistant for a District Court administrative workspace.\n"
            "Task: Generate a concise, meaningful title (3 to 6 words) in Title Case for this conversation.\n"
            "Rules:\n"
            "- Focus on the core task and judicial administrative subject.\n"
            "- If documents are attached, reflect the specific task being performed on them.\n"
            "- Preserve exact statutory references (e.g., 'Section 138 NI Act').\n"
            "- Never use generic names like 'New Conversation', 'Chat', 'AI Request', 'User Instruction'.\n"
            "- Do not use quotes, emojis, or trailing punctuation.\n"
            "- Return ONLY the title text on one single line.\n\n"
            f"User instruction: {instruction_clean}\n"
            f"{files_info}"
        )

        messages = [
            {"role": "system", "content": "You output only concise conversation titles. No conversation or preamble."},
            {"role": "user", "content": prompt},
        ]

        try:
            chunks: list[str] = []
            async def collect():
                async for chunk in self.provider.stream_chat(messages):
                    chunks.append(chunk)

            # Cap title generation at 4 seconds
            await asyncio.wait_for(collect(), timeout=4.0)
            raw_title = "".join(chunks).strip()
            title = clean_title(raw_title)

            # Validate that generated title is reasonable
            lower_title = title.lower()
            if (
                title
                and len(title) >= 3
                and "not an official court record" not in lower_title
                and "i received your" not in lower_title
                and "cannot approve" not in lower_title
                and "error" not in lower_title
            ):
                return (title, "generated")
        except Exception:
            pass

        fallback = heuristic_fallback_title(instruction_clean, attached_files)
        return (fallback, "fallback")

