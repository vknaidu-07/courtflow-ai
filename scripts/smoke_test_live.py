"""Live E2E smoke test using configured .env provider (NVIDIA Nemotron) + real JUDI RAG store."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(str(ROOT))

from fastapi.testclient import TestClient
from app.main import create_app


def run_query(client: TestClient, conv_id: str, question: str) -> None:
    print(f"\n=== QUERY: {question} ===")
    t0 = time.perf_counter()
    ttft = None
    citations = []
    meta = {}
    tokens = []
    with client.stream(
        "POST",
        f"/conversations/{conv_id}/messages",
        json={"content": question},
    ) as resp:
        assert resp.status_code == 200, resp.status_code
        for line in resp.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            ev = json.loads(line[5:].strip())
            if ev.get("type") == "citations":
                citations = ev.get("citations", [])
            elif ev.get("type") == "token":
                if ttft is None:
                    ttft = (time.perf_counter() - t0) * 1000
                tokens.append(ev.get("content", ""))
            elif ev.get("type") == "meta":
                meta = ev
            elif ev.get("type") == "error":
                print("ERROR EVENT:", ev)
    total_ms = (time.perf_counter() - t0) * 1000
    answer = "".join(tokens)
    print(f"TTFT: {ttft:.1f} ms | TOTAL: {total_ms:.1f} ms | CITATIONS_SUPPLIED: {len(citations)}" if ttft else f"TOTAL: {total_ms:.1f} ms | NO TOKENS")
    print("META:", json.dumps(meta))
    print("ANSWER:\n" + answer[:1400])
    if citations:
        top_doc = citations[0]["doc_id"]
        pdf_res = client.get(f"/knowledge/sources/{top_doc}/pdf")
        print(f"TOP PDF /knowledge/sources/{top_doc}/pdf -> HTTP {pdf_res.status_code}, {len(pdf_res.content):,} bytes")


def main() -> None:
    app = create_app()
    print("PROVIDER:", app.state.provider.model, "| BASE:", getattr(app.state.provider, "base_url", ""))
    client = TestClient(app)

    r = client.post("/auth/login", json={"employee_id": "SIM-EMP005", "password": "dev-password"})
    assert r.status_code == 200, r.text

    conv = client.post("/conversations", json={"title": "NVIDIA RAG Verification"}).json()
    cid = conv["id"]

    run_query(client, cid, "Which section of BNSS 2023 covers repeal and savings for trials pending before 1 July 2024? Cite using [C#].")
    run_query(client, cid, "Which court section handles a Section 138 NI Act cheque bounce complaint filing and what checklist applies? Cite using [C#].")
    run_query(client, cid, "What is the exact penalty under Section 999 of the Martian Space Arbitration Act 2099?")

    app.state.knowledge_store.close()
    print("\nNVIDIA LIVE E2E VERIFICATION DONE!")


if __name__ == "__main__":
    main()
