# Known limitations after Milestone 6

- Offline unit tests use an in-memory repository. PostgreSQL integration
  requires a configured Supabase session-pooler database and has not been
  exercised in this workspace.
- The provider is the deterministic offline mock provider. No FreeLLMAPI
  adapter was available to test in this workspace.
- OCR, scanned-document handling, document comparison, generated files,
  sharing, official submission, and approval are intentionally not implemented.
- File extraction is basic text extraction only. Extracted content is stored as
  untrusted content and must be delimited before future model use.
- Browser automation and dependency vulnerability scanning require the
  deployment environment and are not represented as passing claims here.
