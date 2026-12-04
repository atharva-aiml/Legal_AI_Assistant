# Legal AI Assistant

Solo lawyers and small firms keep case knowledge spread across folders, email and memory, so answering one question about a case means re-reading whole documents. I built a case-management system with a document-grounded AI assistant. Every sentence of every answer has to cite a real page, section or table, or the system refuses to answer. Grounding work took a broad "complete chronology" question from 2 of 9 events recovered to 14 of 14. On the free LLM tier, answers come back in 1.5–6 s.

---

## 01 · Problem statement

Lawyers working alone or in small firms run their practice without a system of record. Client details, case files and history are split across email, WhatsApp, local folders and paper. Three things follow from that:

- **Finding a fact means reading everything.** To answer "what did the opposing party argue in their reply?", a lawyer has to re-read the whole file. There is no way to query the case itself.
- **Deadlines live in memory.** Hearings, filings and follow-ups are tracked in notes or not at all, and nothing warns ahead of time.
- **Closed matters are effectively lost.** Past cases stay in archives nobody searches, and routine documents get rewritten from scratch each time.

General chatbots don't solve this. They answer confidently whether or not the information is in the file, and in legal work an answer you can't trace back to a source is worse than no answer.

## 02 · Why the problem matters

- **Who pays:** the individual lawyer. A solo practitioner has no clerk or paralegal, so every lookup and every manual deadline check comes out of time that could be billed.
- **Risk:** a missed hearing or filing date is a professional-liability event, not just an inconvenience. When continuity depends on who remembers what, a small firm loses knowledge every time someone leaves.
- **Why grounding is non-negotiable:** legal facts have to be exact. A paraphrased settlement figure or a made-up clause number can do real harm. That's why the project's first success criterion was that every claim is traceable to a document and a location, and that the assistant says "not found" instead of guessing.
- **Compliance:** the system was designed for Indian practice under the DPDP Act, 2023. Client data is privileged, so firm-level isolation and data-handling limits were built in from the start, not added later.

*I haven't measured lawyers' time savings. The system hasn't been through a user study yet (see §09).*

## 03 · Solution overview

The Legal AI Assistant is a web app where a lawyer manages Clients, Matters (cases), Documents and Deadlines. Each Matter has an AI assistant that answers questions only from that Matter's documents. Uploaded PDFs, Word files and scanned images go through a background pipeline that keeps their real structure: page numbers, heading hierarchy, tables and embedded diagrams. The pipeline OCRs and captions images, splits the text into chunks that never cross a page or section boundary, embeds them locally and stores them in Postgres with pgvector. At question time, a small Matter is sent to the LLM in full so a broad question can't miss anything. A large Matter goes through exact-identifier lookup ("page 54", "table 3") plus hybrid vector and keyword search fused with RRF, and a relevance gate refuses before the LLM is ever called. Every answer is then checked sentence by sentence in code: any sentence without a valid citation is removed, and an answer with no citations can't be saved to the database at all. The stack is a Next.js frontend that only renders UI, plus one FastAPI backend that handles auth, CRUD and AI.

## 04 · System architecture

Four diagrams (JPG, 2× resolution) are in `portfolio/diagrams/`:

1. **`01_system_architecture.jpg`** shows the UI-only Next.js frontend, the single FastAPI process (public `/api` routers, in-process AI bridges, ingestion, chat, local ONNX models, the reminder scheduler), Postgres + pgvector, object storage and the Gemini API.
2. **`02_document_ingestion.jpg`** follows a document from upload to `document_chunks`: format-specific structure extraction, embedded-image handling, chunk boundaries and sizing, embedding, and the ready/failed status.
3. **`03_query_retrieval.jpg`** shows the two retrieval paths (full context below 400K characters; otherwise exact IDs, vector and keyword search fused with RRF), the refusal gate and how the prompt is assembled.
4. **`04_generation_grounding.jpg`** shows generation, the sentence-level citation check, the one corrective regeneration, the BR-006 write-path gate and how the answer is persisted.

## 05 · Technology choices & reasoning

Every choice below was tested on real legal documents before I committed to it. Most entries also note what was rejected or replaced.

| Area | Chosen | Why | Rejected / replaced |
|---|---|---|---|
| **LLM** | Google Gemini `gemini-3.5-flash-lite` (temperature 0), with automatic fallback to `3.1-flash-lite` on a 429 | Cost: free tier. On real Matters it cited the same sources as the earlier paid baseline, with 1.5–6 s latency. Called through Gemini's OpenAI-compatible endpoint, so switching providers needed no code changes outside the adapter. | **OpenAI `gpt-4o-mini`**, the original choice. It worked well but cost money and took ~10 s on large prompts. **`gemini-2.5-flash`** returned 404 because it's retired. **`gemini-3.8-flash`** took 212 s for one answer. |
| **Vector store** | **Postgres 16 + pgvector** | One database for relational data, vectors *and* full-text search. Retrieval scoping (`matter_id`, ready documents only) is a plain SQL `WHERE`, and keyword search uses built-in `tsvector`. | A separate vector DB (Pinecone, Weaviate and similar) would mean a second system to keep in sync, a second isolation boundary to get right, and extra cost. None of that is justified at this scale (≥50 Matters × 500 documents). |
| **Embeddings** | `all-MiniLM-L6-v2` (384-d) via **fastembed on ONNX Runtime** | Runs locally, with no per-call cost and no document text sent out for embedding. | **sentence-transformers + PyTorch** gave identical vectors (cosine 1.000000 on 665/669 chunks) but brought in 667 MB of PyTorch. Switching cut model RAM from 470 MB to 206 MB. |
| **OCR** | **RapidOCR** (PP-OCR on ONNX) | Mean word recall of 0.941 against the PDF text layer, compared with 0.277 for EasyOCR. | **EasyOCR** crashed the entire Python process (`0xC0000005`) on full-page scans on the 7 GB dev machine. In production that would take down the backend. |
| **Document parsing** | `pypdf` + **`pdfplumber`** (PDF), `python-docx` (DOCX) | pdfplumber reads each character's font size and boldness, so headings come from real typography. Its headings matched the DOCX version of the same file 11/11. | A regex heading heuristic on raw PDF text detected 0 of 130 headings. |
| **Backend framework** | **FastAPI** (Python 3.13), one process | The AI ecosystem is in Python. A single deployable removes an internal HTTP hop and an unauthenticated internal API. | **Spring Boot (Java) for CRUD + a separate Python AI service**, the original split. I ported it with a 189-step parity script: 182/189 responses were identical, and the 7 differences were intended fixes. |
| **Frontend** | **Next.js 15** (App Router, React 19, TypeScript strict), UI only | Server Components for fast pages. The frontend has no database access, so it can never bypass backend authorization. | Next.js API routes with direct DB access, rejected on purpose so all authorization happens in one place. |
| **Auth** | Self-built: bcrypt (cost 12) passwords and DB-backed sessions (SHA-256 token hashes, httpOnly cookie) | Sessions are truly revocable, and no third party holds credentials for privileged legal data. | **Clerk** (managed auth), tried on day one and replaced the same day: I chose to own credential and session handling myself. |
| **Schema** | **Drizzle** migrations in a standalone `/database` package | One tool owns the schema regardless of backend language, so it survived the Java → Python port without changes. | Letting each backend ORM create or alter its own tables. |

## 06 · Challenges & trade-offs

**Latency vs. completeness, and the biggest design reversal.** I started with standard top-8 RAG. On a 60-page test matter, "create a complete chronology" recovered 2 of 9 events. The answers were spread across pages that didn't look like the question, so ranking couldn't find them. I reversed the default: if a Matter's text fits under a cap, *every* chunk goes to the LLM. The cost was real. On the old model, full-context answers took 10–15.5 s against an 8 s target, and I accepted that knowingly. I raised the cap from 150K to 400K characters after testing the hard limit directly: a 712K-character prompt failed at 142,948 tokens against a 128K ceiling, and 400K leaves ~34% headroom. On Gemini, the largest real Matter (353K characters, 83K tokens) now answers in 4.8 s. Above the cap the system falls back to ranked retrieval and **tells the lawyer** that the answer used the most relevant sections, not everything.

**Cost.** Moving to Gemini's free tier brought LLM cost to zero, but the tier allows 250K input tokens per minute per model, which is about 3 full-context questions a minute on the largest Matter. The adapter falls back to a second model *only* on a 429, since each model has its own quota. I deliberately did **not** raise the context cap to use Gemini's bigger window, because larger prompts would hit the per-minute quota sooner. Free-tier prompts may also be used by Google for training. That's fine for synthetic test data but not for real client data, so production needs the paid tier (same code, different key).

**Hallucination control.** Prompting alone wasn't enough, so the guardrails are in code:
- When nothing passes the RRF relevance threshold (0.01), the LLM is **never called** and the response is a fixed "not found" string.
- Every sentence needs a `[N]` marker that maps to a context item that was actually supplied. If it doesn't have one, the sentence is removed, never shown as if verified. A failed answer gets exactly one corrective regeneration.
- A database-level rule (BR-006) rejects any assistant message without citations unless it is one of the two fixed refusals.
- Real failures fixed along the way: the model inferred facts from a section's *title* ("Corporate Governance Lessons" → invented details about "UCIL"). The sentence splitter broke "Apex Components Pvt. Ltd." in two and detached its citation. Bare numbers like "page 54" got matched to context item `[54]`. Each fix was confirmed against a live query.
- A known limitation I couldn't fully fix: the model sometimes generalizes a fact from one topic to a related one (rent-ledger gap → "the payments"). Prompt changes reduced it but didn't remove it.

**Chunking strategy.** The first chunker joined every page into one string and cut it every 2,800 characters. Chunks broke mid-word, and the `page_number` column held the chunk index, not a page number. It also quietly truncated embeddings: the model's real limit is 256 tokens, and this legal text measures ~5.0 characters per token, so **45–100% of chunks were being cut short with no error**. The final design:
- Chunking runs per real page and per section, and also starts a new chunk at a change of chunk type (prose / table / image) or a new table or image. A chunk never crosses any of these boundaries.
- Splits fall on paragraph, then sentence, then word boundaries, with overlap made of whole sentences.
- Chunks are 1,000 characters with a 150-character overlap (850 for denser tables), chosen by sweeping sizes against the real tokenizer: 0 of 418 chunks go over the limit, and the largest is 216 tokens.
- Each chunk stores its real page, its full heading breadcrumb ("53. Access to Justice > Mass claims…"), its chunk type and its table or image number. These are shown to the model as labels, so it can tell *where* text is but never infer *what* it says from a label.

## 07 · Implementation details

- **Clean layering, tested with fakes, not mocks.** `domain/` holds frozen dataclasses and business rules with no I/O. `application/` holds services plus `typing.Protocol` ports. `infrastructure/` holds the adapters, and `web/` holds the routers. Citation verification, RRF and identifier extraction are pure functions with their own unit tests. Service tests run against hand-written in-memory fakes, so they test behavior rather than call sequences.
- **Raw SQL on purpose.** Repositories use SQLAlchemy `text()` instead of the ORM, to control the `::vector` cast explicitly and keep the retrieval SQL readable. Keyword search reuses Postgres's stemming but switches `plainto_tsquery` from AND to OR. Under AND, "how long is the lease term?" matched zero rows against "the term is 36 months". A real-Postgres regression test locks this in, and I checked that test by temporarily reverting the fix and confirming it fails.
- **Exact-identifier retrieval.** A regex finds "page / section / table / image / figure N" in the question. It worked on 12/12 test questions, with zero false positives on "$470 million" or "1991". The matches are fetched by direct SQL equality and added to the ranked results, never capped and never blocked by the relevance gate.
- **Structure-aware extraction.**
  - **PDF:** headings come from each document's own font-size scale. Wrapped titles are merged, and running headers and footers are dropped when they repeat on more than half the pages.
  - **DOCX:** real page numbers come from author-placed page-break markers, which raised page-numbered chunks from 0/128 to 128/128.
  - **Images:** embedded images are deduplicated by SHA-256. One 60-page PDF reported the same 3 images on all 60 pages, which caused a 5-minute OCR hang; after deduplication it ingests in 52 s. Images are then assigned to every page that *actually* draws them, verified with a content-stream `Do` check: 16 real occurrences instead of 3, still with only 3 caption calls.
- **Captions add information, never cause failure.** A Gemini vision caption sits next to the OCR text, so a flowchart keeps its step order. JPEG2000 and other unsupported formats are re-encoded to PNG first. If captioning fails, the image keeps its OCR text, so one bad diagram no longer fails a 60-page document.
- **No silent failures.** Ingestion always ends in `ready` or `failed` with an error message. Firm isolation (BR-008) is checked in every handler, and a cross-firm request returns 404, never 403.
- **Lean deployment image.** Removing PyTorch shrank the backend image from ~1.7 GB to ~0.69 GB unpacked (~306 MB compressed).

## 08 · Evaluation & measurable results

**How it was evaluated.** There is no formal labeled benchmark yet (see §09). Evaluation was done three ways:

1. **Automated tests:** 315 pytest tests (domain, application layer against fakes, infrastructure, and API tests against real Postgres), including a happy-path test and a cross-firm isolation test for each endpoint.
2. **Real test documents:** multi-format legal fixtures at 10, 30 and 60 pages (PDF, DOCX, XLSX) plus a scanned-document set. Each fix was checked by reading the source document directly and comparing it with the stored chunks and the live answer.
3. **Before/after measurements** on the specific failure each change addressed.

**Verified results**

| What | Before | After |
|---|---|---|
| "Complete chronology" events recovered (60-page matter) | 2 / 9 | **14 / 14**, all cited |
| Chunks silently truncated by the embedding model | 45–100% | **0 / 418** (max 216 of 256 tokens) |
| DOCX chunks carrying a real page number | 0 / 128 | **128 / 128** |
| PDF heading detection vs. the same file's DOCX headings | 0 / 130 (regex) | **11 / 11** |
| Identifier extraction (page/section/table/image) | — | **12 / 12**, 0 false positives |
| OCR mean word recall vs. PDF text layer | 0.277 (EasyOCR) | **0.941** (RapidOCR) |
| Embedded-image occurrences captured (60-page PDF) | 3 | **16** (still 3 vision calls) |
| Upload of a 60-page PDF with shared image resources | hung > 5 min | **52 s** |
| Chat latency | ~10 s (gpt-4o-mini) | **1.5–6 s**; 83K-token full-context answer in 4.8 s |
| LLM cost | paid API | **$0** (free tier) |
| Backend image size | ~1.7 GB / 607 MB compressed | **~0.69 GB / ~306 MB** |
| Embedding RAM | 470 MB | **206 MB**, identical vectors (cosine 1.000000) |
| Java → Python backend port | — | **182 / 189** identical responses; 7 intended fixes |

Grounding behavior I checked live: questions about absent facts return the exact not-found string. Out-of-scope questions ("what are the strongest documents for the developer?") return the separate out-of-scope response. Page-count questions are answered from real document metadata, not from the document's own printed text, which was wrong in one test file (it said 10 pages; the file has 11).

## 09 · What I would improve next

1. **A real evaluation harness.** A labeled question set per test Matter, with expected source pages, scored automatically in CI for citation precision, answer completeness and refusal correctness. That would replace one-off live checks with a regression number that can be tracked over time.
2. **Production-grade privacy.** Move to Gemini's paid tier or another no-training provider before any real client data goes in, to meet the project's own requirement that no client data trains a third-party model.
3. **A durable ingestion queue.** Replace the thread-per-upload with a job queue that has retries, so a server restart can't leave a document stuck in `processing`.
4. **Retrieval that scales.** Add an ANN index (HNSW) on embeddings, add a cross-encoder reranker on the ranked path, and add a map-reduce path for Matters above the 400K cap so completeness holds at any size.
5. **Clause-level citations.** Store clause, exhibit and annexure numbers at ingestion so "clause 7.2" becomes an exact lookup like "page 54" already is.
6. **Deployment and storage.** Add a Cloudflare R2 storage adapter (the port already exists), real email reminders, and a hosted deployment, followed by a usability test with practising lawyers to measure actual time saved.
7. **Smaller fixes:** update the Playwright end-to-end tests that broke after the UI redesign, and export generated drafts as real DOCX/PDF instead of plain text.
