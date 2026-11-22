"""Check local runtime health; opt into a real-AI synthetic DOCX smoke test."""

import argparse
import io
import json
import os
import sys
from urllib.parse import urlsplit

import httpx
from docx import Document


def report_bytes() -> bytes:
    document = Document()
    document.add_heading("Synthetic maze report", level=1)
    for text in [
        "SYNTHETIC — NOT AN OFFICIAL COURT RECORD",
        "Algorithm: breadth-first search (BFS).",
        "Benchmark: 137 mazes.", "Solved: 129 mazes.",
        "Average solution time: 2.7 seconds.",
        "Limitation: diagonal movement is not supported.",
    ]:
        document.add_paragraph(text)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def verify(url: str, live: bool) -> None:
    if urlsplit(url).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("This synthetic smoke test is restricted to localhost")
    with httpx.Client(base_url=url, timeout=90.0) as client:
        response = client.get("/health")
        response.raise_for_status()
        health = response.json()
        print("Runtime:", json.dumps(health), flush=True)
        if not live:
            return
        if not (health.get("demo_mode") and health.get("storage") == "memory"
                and health.get("provider") == "live"):
            raise RuntimeError("Live smoke requires explicit in-memory demo mode and a real AI provider")
        conversation_id = None
        try:
            login = client.post("/auth/login", json={
                "employee_id": "SIM-EMP005",
                "password": os.environ.get("COURTFLOW_SMOKE_PASSWORD", "dev-password"),
            })
            login.raise_for_status()
            print("Synthetic employee login: PASS", flush=True)
            upload = client.post("/files/upload", files={"file": (
                "stage0_synthetic_maze_report.docx", report_bytes(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )})
            upload.raise_for_status()
            file_id = upload.json()["id"]
            conversation = client.post("/conversations", json={"title": "Synthetic runtime verification"})
            conversation.raise_for_status()
            conversation_id = conversation.json()["id"]
            response = client.post(f"/conversations/{conversation_id}/messages", json={
                "content": "Give exactly five key points from this report: algorithm, benchmark size, solved count, average time, and limitation. Include the exact figures.",
                "file_ids": [file_id],
            })
            response.raise_for_status()
            events = [json.loads(line[6:]) for line in response.text.splitlines()
                      if line.startswith("data: ")]
            if not events or events[-1]["type"] != "done":
                raise RuntimeError("AI response did not complete successfully")
            answer = "".join(event.get("content", "") for event in events
                             if event["type"] == "token")
            if not all(value in answer.lower() for value in ["137", "129", "2.7", "diagonal"]):
                raise RuntimeError("The answer did not preserve the synthetic report facts")
            if not ("bfs" in answer.lower() or "breadth" in answer.lower()):
                raise RuntimeError("The answer omitted the report's algorithm")
            print(answer, flush=True)
            print("Live DOCX upload / grounded response / completion: PASS", flush=True)
        finally:
            if conversation_id:
                client.delete(f"/conversations/{conversation_id}")
            client.post("/auth/logout")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--live", action="store_true", help="Send a synthetic DOCX to the real AI service")
    args = parser.parse_args()
    verify(args.url, args.live)
