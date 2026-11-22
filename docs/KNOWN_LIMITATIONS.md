# Known limitations — Stage 0, 22 November 2026

- The local server explicitly uses `DEMO_MODE=true`: metadata/history are held
  in memory and do not survive a process restart. Uploaded bytes use local storage.
  This is a synthetic demonstration, not durable institutional storage.
- Database startup failures stop startup without switching storage. Live
  PostgreSQL/RLS and backup/restore require separate Stage 1 verification against
  an identified disposable simulation database; Stage 0 does not certify them.
- Real AI is configured independently of database backend. Missing credentials
  result in an unavailable provider, never silent mock output. Mock AI requires
  explicit demo selection; injected offline test dependencies remain supported.
- The development-password verification bypass has been removed. Demo account
  credentials are legitimate synthetic credentials, not password overrides.
  MFA, full account lifecycle and production security remain later work.
- OCR, structured record comparisons, approved administrative RAG, generated
  document artifacts and real approval workflows remain incomplete. Separate
  legal intelligence modules do not establish completion of these capabilities.
- Attachment IDs are not yet persistently associated with message history, so
  document follow-ups need Stage 3 context work. Extraction/prompt limits remain.
- A synthetic live-provider smoke test verifies a small set of DOCX facts. It
  does not establish benchmark accuracy or approve confidential-data processing.
- No production hosting, privacy authorization, vulnerability scan or official
  workflow validation is claimed. See BLUEPRINT_GAP_ANALYSIS_AND_ROADMAP.md.
