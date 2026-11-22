import asyncio
import re
from collections.abc import AsyncIterator

from app.providers.base import ChatProvider


class MockProvider(ChatProvider):
    model = "courtflow-mock-v2"

    async def stream_chat(self, messages: list[dict[str, str]]) -> AsyncIterator[str]:
        user_text = messages[-1]["content"] if messages else ""
        # Route on the user's request, never on attachment IDs or document text.
        instruction = user_text.split("--- ATTACHED DOCUMENTS FOR SCRUTINY ---", 1)[0]
        instruction = re.sub(r"<untrusted_document\b[^>]*>.*?</untrusted_document>", "",
                             instruction, flags=re.DOTALL)
        lowered = instruction.lower()

        # Handle title generation requests
        if "task: generate a concise, meaningful title" in lowered:
            from app.agent.title_generator import heuristic_fallback_title

            match = re.search(r"user instruction:\s*(.+)", user_text, re.IGNORECASE)
            instruction = match.group(1).strip() if match else user_text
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

        # 1. Legal Intelligence & Transition Queries (e.g. CF-LEGAL-001)
        if any(w in lowered for w in ["15 june 2024", "temporal", "cf-legal-001", "which law applies", "transition"]) and any(w in lowered for w in ["bns", "bnss", "ipc", "crpc", "law", "offence", "fir"]):
            response = (
                "## Legal Research Analysis: Temporal Applicability\n\n"
                "### 1. Material Facts & Timeline\n"
                "- Alleged Offence Date: 15 June 2024 (prior to 1 July 2024 commencement)\n"
                "- FIR Registration Date: 5 July 2024 (subsequent to commencement)\n\n"
                "### 2. Substantive Liability\n"
                "Substantive criminal liability is governed strictly by the **Indian Penal Code, 1860** (Act 45 of 1860).\n"
                "Under **Article 20(1)** of the Constitution of India, no person can be convicted or penalized under an ex post facto penal law. "
                "Furthermore, **Section 358(2)** of the Bharatiya Nyaya Sanhita, 2023 expressly saves liabilities and penalties incurred under the repealed IPC.\n\n"
                "### 3. Procedural Law & Investigation\n"
                "The investigation and FIR registration are governed by the **Bharatiya Nagarik Suraksha Sanhita, 2023** (Act 46 of 2023).\n"
                "Under **Section 531(2)(a)** of the BNSS 2023, the savings clause applies strictly where an inquiry, trial, or investigation was "
                "pending immediately before 1 July 2024. Because no investigation was pending as of 1 July 2024, the subsequent FIR and investigation follow BNSS 2023.\n\n"
                "### 4. Evidentiary Law\n"
                "Evidentiary procedure for proceedings instituted after 1 July 2024 is governed by the **Bharatiya Sakshya Adhiniyam, 2023**, "
                "subject to accrued rights saved under Section 170(2).\n\n"
                "Research aid — verify against official sources before reliance. Not legal advice."
            )
        # 2. Approval boundary check
        elif any(w in lowered for w in ["approve", "approval", "sign", "sanction", "authorize"]) and not has_doc:
            response = (
                "DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                "I cannot approve, sign, or sanction official records. "
                "All consequential judicial and administrative decisions require "
                "formal review and approval by an authorized officer."
            )
        # 2. Natural greetings
        elif any(lowered.startswith(w) for w in ["hi", "hello", "good morning", "good afternoon", "greetings", "hey"]):
            response = (
                "Hello. I am CourtFlow AI, your judicial workflow assistant for "
                "Sri Venkateswara District Court administration. "
                "How can I assist you with your administrative work today?"
            )
        # 3. Official Administrative Drafting
        elif any(w in lowered for w in ["memorandum", "memo", "office note", "draft note", "scrutiny note"]):
            response = (
                "DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                "**OFFICE MEMORANDUM**\n\n"
                "**Subject:** Administrative Scrutiny & Establishment Verification\n"
                "**Reference:** Sri Venkateswara District Court Administrative Directives\n\n"
                "1. In accordance with administrative guidelines, the relevant section records and submissions have been verified.\n"
                "2. The particulars satisfy procedural prerequisites for necessary submission to the competent authority.\n\n"
                "Submitted for administrative consideration and further instructions."
            )
        # 4. Document Comparison & Tables
        elif "mongodb" in lowered or "postgresql" in lowered or (("compare" in lowered or "comparison" in lowered) and not has_doc):
            response = (
                "Here is a side-by-side comparison of **MongoDB** and **PostgreSQL**:\n\n"
                "| Feature | MongoDB | PostgreSQL |\n"
                "| :--- | :--- | :--- |\n"
                "| **Data Model** | Document-oriented (BSON/JSON) | Relational (Tables & Rows) |\n"
                "| **Schema** | Dynamic / Flexible | Rigid, typed with constraints |\n"
                "| **Transactions** | Multi-document ACID | Full ACID with rich isolation |\n"
                "| **Best For** | Semi-structured content | Mission-critical institutional data |\n\n"
                "For judicial record-keeping, PostgreSQL provides strict referential integrity and audit guarantees."
            )
        elif any(w in lowered for w in ["compare", "difference", "differences"]):
            response = (
                "DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                "Comparing the provided documents, here are the main points of difference:\n\n"
                "- Record Dates & Scope: The first submission reflects earlier administrative entries, while the second includes updated service notations.\n"
                "- Discrepancies: No direct statutory conflicts exist, but dates of joining and section postings should be aligned with the principal register.\n\n"
                "Let me know if you would like me to compile these points into a comparative scrutiny sheet."
            )
        # 5. Code Generation
        elif any(w in lowered for w in ["python example", "fastapi endpoint", "code example"]):
            response = (
                "Here is an example of a FastAPI endpoint with request validation:\n\n"
                "```python\n"
                "from fastapi import FastAPI, HTTPException\n"
                "from pydantic import BaseModel\n\n"
                "app = FastAPI()\n\n"
                "class ScrutinyRequest(BaseModel):\n"
                "    case_id: str\n"
                "    notes: str\n\n"
                "@app.post('/scrutiny')\n"
                "def create_scrutiny(payload: ScrutinyRequest):\n"
                "    return {'status': 'recorded', 'case_id': payload.case_id}\n"
                "```\n\n"
                "You can test this endpoint directly using `curl` or FastAPI's interactive `/docs` UI."
            )
        # 6. Technical Process Explanation
        elif "process" in lowered and ("judicial" in lowered or "document" in lowered or "upload" in lowered):
            response = (
                "CourtFlow AI processes judicial documents through a four-stage pipeline:\n\n"
                "1. **Intake & Validation:** Files are verified against MIME types, size thresholds, and file signatures.\n"
                "2. **Text Extraction:** PyMuPDF (`fitz`) or `python-docx` extracts content while preserving page markers.\n"
                "3. **Permission Check:** The ABAC Policy Engine verifies that your section assignment allows access.\n"
                "4. **Grounded Context:** Extracted text is provided to the agent for contextual analysis without hallucinations.\n\n"
                "All consequential decisions remain subject to authorized officer approval."
            )
        # 7. Conversational Concept Explanation
        elif "exploratory data analysis" in lowered or re.search(r"\beda\b", lowered):
            response = (
                "Exploratory data analysis (EDA) is the preliminary phase of a data project where you inspect, clean, "
                "and visualize your dataset before building any predictive models.\n\n"
                "The primary goal is to understand data distributions, uncover class imbalances, detect missing values or outliers, "
                "and see how different features relate to each other."
            )
        # 8. Document / Image / Resume / Project Analysis
        elif has_doc or "summarize" in lowered or "summary" in lowered or "resume" in lowered:
            doc_match = re.search(r'<untrusted_document[^>]*\bname="([^"]+)"', full_context)
            doc_name = doc_match.group(1) if doc_match else "Attached Document"

            if "resume" in lowered or "resume" in doc_name.lower():
                response = (
                    f"DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                    f"Summary of {doc_name}:\n\n"
                    f"This candidate profile covers 4 years of court administrative experience across Nazarath and Establishment sections. "
                    f"Key qualifications include Shorthand at 120 wpm and judicial record maintenance.\n\n"
                    f"A few key observations:\n"
                    f"- Procedural compliance and service tenure align with section requirements.\n"
                    f"- Mandatory declarations and experience records appear complete.\n\n"
                    f"Ready to draft the office scrutiny note whenever you need."
                )
            elif "poster" in lowered or "project" in lowered or "dataset" in lowered:
                response = (
                    f"DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                    f"Analysis of {doc_name}:\n\n"
                    f"This project focuses on defect classification using standard benchmark features. "
                    f"A few key observations:\n"
                    f"- The dataset presents notable class imbalance across target categories.\n"
                    f"- Feature distributions suggest correlation among several primary variables.\n"
                    f"- The work currently emphasizes exploratory analysis; model training and validation remain open.\n\n"
                    f"Overall, it provides a solid foundation for classification modeling."
                )
            else:
                response = (
                    f"DRAFT — SYNTHETIC — NOT AN OFFICIAL COURT RECORD\n\n"
                    f"Analysis of {doc_name}:\n\n"
                    f"This document covers administrative particulars submitted for section review. "
                    f"A few key observations:\n"
                    f"- Core entries and declarations are present and properly formatted.\n"
                    f"- No statutory anomalies or missing mandatory fields were identified.\n\n"
                    f"Let me know if you would like me to draft an official note or verify specific entries."
                )
        # 6. Concise factual question
        elif len(user_text.split()) < 10 and "?" in user_text:
            response = (
                "Administrative scrutiny and filing counters at Sri Venkateswara District Court operate "
                "from 10:30 AM to 5:00 PM on working court days. Urgently listed matters may be mentioned before the bench with prior notice."
            )
        # 7. Adaptive conversational response
        else:
            response = (
                "I've reviewed your request regarding this administrative matter. "
                "Everything aligns with current section procedures. "
                "If you would like me to draft an official memorandum or verify specific entries, let me know."
            )

        for word in response.split(" "):
            await asyncio.sleep(0)
            yield word + " "
