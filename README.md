# Legal AI Assistant

**A case-management workspace for small law firms, with an AI assistant that answers questions about a matter's own documents and cites every claim.**

![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white)
![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-4169E1?logo=postgresql&logoColor=white)
![Gemini](https://img.shields.io/badge/LLM-Google%20Gemini-8E75B2?logo=googlegemini&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest%20%7C%20Playwright-0A9EDC)

You upload the files for a case, and the assistant answers from those documents only. Each answer has clickable citations to the exact file, page and section heading. If the documents don't cover the question, it says so. If the question asks for a legal judgment, it declines.

The grounding rules are enforced in code, not left to a prompt:

- a SQL filter keeps every query inside one firm and one matter;
- when nothing clears the relevance threshold, the model is never called;
- after generation, every citation is checked against the passages that were actually retrieved.

> [!IMPORTANT]
> This is a portfolio project. It is a working, tested, end-to-end build, but it is **not** a production legal system and does **not** provide legal advice. See [Known limitations](#known-limitations).

<p align="center">
  <img src="diagram_refined/diagrams/01_system_architecture.jpg" alt="High-level architecture: a Next.js frontend, one FastAPI backend with the AI module in-process, PostgreSQL with pgvector, object storage and the Gemini API" width="880">
</p>

---

## Table of contents

- [Features](#features)
- [How it differs from "chat with a PDF"](#how-it-differs-from-chat-with-a-pdf)
- [Architecture](#architecture)
- [The RAG pipeline](#the-rag-pipeline)
- [Security](#security)
- [Technology stack](#technology-stack)
- [Repository structure](#repository-structure)
- [Getting started](#getting-started)
- [Configuration](#configuration)
- [Testing](#testing)
- [Deployment](#deployment)
- [Project status and roadmap](#project-status-and-roadmap)
- [Known limitations](#known-limitations)
- [Documentation](#documentation)
- [License and disclaimer](#license-and-disclaimer)

---

## Features

The data model is **Firm → Clients → Matters → Documents / Deadlines**. A Matter is the unit of work: documents, chat history and deadlines all belong to one.

| Area | What it does |
|---|---|
| **Clients and Matters** | Firm-scoped create, read, update and delete, with master–detail views, sorting and a dashboard of active and recent matters. |
| **Document ingestion** | Upload PDF, DOCX and image files. Text, headings, tables and embedded diagrams are extracted. Status is always visible: `uploading → processing → ready` or `failed`. |
| **AI chat per Matter** | Grounded answers with inline citations to file, page and section. You can edit a message to branch the conversation, regenerate an answer, pin answers, dictate questions by voice and have answers read aloud (browser speech APIs). |
| **Deadlines and notifications** | Deadlines per Matter with lead-time reminders, produced by an hourly scan that never sends the same reminder twice. A Matter can't be closed while it has open deadlines, and the error names them. |
| **Draft generation** | Built-in templates are filled with a Matter's and Client's data. The result is saved as a new Document, which the assistant can then answer questions about. |
| **Search** | Postgres full-text search across Clients and Matters. |
| **Accounts** | Self-hosted authentication (no third-party provider), firm profile, account settings and password change. |

## How it differs from "chat with a PDF"

| A basic "chat with a PDF" | This project |
|---|---|
| One flat block of text, cut into fixed-size chunks | **Structure-aware ingestion.** Heading hierarchy is preserved. Tables are extracted row by row. Embedded diagrams are both OCR'd and described by a vision model. A chunk never spans two pages, headings, tables or images. |
| Vector search for the top results | **Hybrid retrieval.** Exact identifiers (`page 54`, `Table 3`, `§15`) are matched in SQL. Vector similarity and Postgres full-text results are then merged with Reciprocal Rank Fusion. |
| "Answer only from the context" in the prompt | **Grounding enforced in code.** Matter isolation is a SQL `WHERE` clause. Below the relevance threshold the model is never called. After generation, each citation is checked and unsupported sentences are removed. |
| Citations are a guess at the page | **Stored `Citation` rows** with the document, page number, section path and quoted excerpt. They survive deletion of the source file. |
| The same approach at any size | **Two regimes, chosen by size.** Below about 400K characters the model sees every chunk, so "summarise everything" is complete. Above that, ranked hybrid retrieval is used, and the answer tells the user which regime produced it. |
| "Not found" is treated as an error | A fixed `NOT_FOUND` reply when the documents don't cover the question, and a separate `OUT_OF_SCOPE` reply for requests for legal judgment. |

## Architecture

The system is a frontend, one backend and one database. **The browser never touches the database**: every read and write is an HTTP call to the backend.

| Component | Responsibility | Notes |
|---|---|---|
| [`frontend/`](frontend/) | UI only | Next.js 15 App Router, React 19, strict TypeScript. No database driver and no API routes of its own. Server Components forward the session cookie explicitly; client components use `credentials: 'include'`. |
| [`backend-python/`](backend-python/) | Authentication, all CRUD and all AI | FastAPI, Python 3.13, one process. It serves the public `/api/*` routes and runs document ingestion and the chat pipeline, which `/api` calls in-process after checking authentication and matter ownership. |
| [`database/`](database/) | The Postgres schema | Drizzle Kit migrations, kept separate from the backend. The backend reads and writes the tables but never creates or alters them. |

The backend uses **PostgreSQL 16 with `pgvector`**. Files are stored outside the database, behind a `StorageService` interface (a local `uploads/` folder in development).

The backend follows a layered (ports and adapters) design:

```
domain/          Frozen dataclasses and business rules. No framework code, no I/O.
application/     One service per entity, plus ports defined as typing.Protocol classes.
infrastructure/  Adapters: raw-SQL repositories, embeddings, OCR, LLM, storage, scheduler.
web/             FastAPI routers, error shapes, the composition root.
```

Ingestion runs in a background thread, so the upload response doesn't wait for it. Chat is synchronous, because the user is waiting for the answer. There is no message queue yet. That is a deliberate scope decision, and every failure still ends in a visible `Document.status`.

> [!NOTE]
> Until November 2026, authentication and CRUD ran in a separate Spring Boot service that called the Python AI service over HTTP. It was ported to Python with response-for-response parity, as recorded in [`08-Technology-Decision-Log.md`](08-Technology-Decision-Log.md).

The diagrams in this README are in [`diagram_refined/diagrams/`](diagram_refined/diagrams/) (JPG plus editable SVG). The older, more detailed set in [`diagrams/`](diagrams/) also covers chunking, citations, the data model, context-window management and the user journey. Some of those still show the earlier three-service layout.

## The RAG pipeline

The full design is in [`06-AI-Architecture.md`](06-AI-Architecture.md), and its evolution, including every real bug found and fixed, is in [`RAG-Pipeline-Development-History.md`](RAG-Pipeline-Development-History.md).

### Ingestion

`IngestionService.ingest()` runs fetch → extract → chunk → embed → store, and always ends with the Document in `ready` or `failed`.

<p align="center">
  <img src="diagram_refined/diagrams/02_document_ingestion.jpg" alt="Document ingestion: upload, API, background worker, extract structure, enrich images, chunk, label, embed and index, ending in Ready or Failed" width="880">
</p>

- **Extraction** depends on the file type.
  - **PDF** (`pdfplumber` and `pypdf`): font metrics per character determine heading levels; tables are detected and excluded from the prose pass; real page numbers are kept. Embedded images are deduplicated by content hash and assigned to the pages that actually draw them.
  - **DOCX** (`python-docx`): the document is walked in order, with headings taken from the real paragraph styles, tables from the real table elements, and page numbers from page-break markers where present.
  - **Images and embedded diagrams** are OCR'd with RapidOCR for exact text and described by a Gemini vision model for structure and flow. A failed description is logged and skipped; it never fails the Document.
- **Chunking** ([`app/domain/chunk.py`](backend-python/app/domain/chunk.py), a pure function) packs whole sentences into chunks of about 1,000 characters (850 for tables) with about 150 characters of overlap. A change of page, heading, chunk type or element number always starts a new chunk, so each chunk maps to exactly one real location.
- **Embedding** uses `all-MiniLM-L6-v2` (384 dimensions) through `fastembed` on ONNX Runtime. It runs locally, with no API key, no per-call cost and no PyTorch.
- **Storage** is a raw SQL insert into `document_chunks` with an explicit `CAST(:embedding AS vector)`.

### Query

In `ChatService`:

<p align="center">
  <img src="diagram_refined/diagrams/03_query_retrieval.jpg" alt="Query pipeline: small cases send every chunk to the model; large cases use exact-ID match plus vector and keyword search merged with RRF behind a relevance gate" width="880">
</p>

1. If the Matter has no `ready` Document, the API returns HTTP 422 instead of an answer.
2. **Corpus of 400,000 characters or fewer:** every chunk is sent to the model, with no ranking and no threshold (`full_context = true`).
3. **Larger corpus:** hybrid retrieval.
   - A regular expression extracts page, section, table or image numbers, which are looked up directly in SQL. These hits bypass the relevance threshold.
   - Vector search (top 20) and keyword search (top 20) run in parallel. The keyword query joins terms with OR, because Postgres's default AND logic returns nothing if one word is missing from the text.
   - Results are merged with Reciprocal Rank Fusion (`k = 60`).
   - If nothing clears the threshold and there is no exact hit, the model is not called and the fixed `NOT_FOUND` reply is returned.

### Generation and grounding

<p align="center">
  <img src="diagram_refined/diagrams/04_generation_grounding.jpg" alt="Generation and grounding: Gemini drafts an answer, each sentence's citation is checked, uncited sentences are dropped, one regeneration is allowed, and a citation gate blocks uncited answers from being saved" width="880">
</p>

- The model is Google Gemini, called through its OpenAI-compatible endpoint with the `openai` SDK, at `temperature = 0`. The system prompt requires citations, and each context passage is labelled with its real `(Page N)`, `(Section: "…")` or `(Table N)`. If one model hits its rate limit (HTTP 429), the next model in `LLM_CHAT_MODELS` is tried.
- `verify_citations()` (a pure function) splits the answer into sentences and removes any factual sentence whose `[n]` marker doesn't point to a chunk retrieved for this question. If anything was removed, the answer is regenerated once. If that still fails, the cleaned answer is kept with a visible note about the gap.
- `validate_assistant_message()` (business rule BR-006) refuses to store an assistant message that has content but no citations, except for the fixed `NOT_FOUND` and `OUT_OF_SCOPE` replies.

> This is a **deterministic pipeline, not an agent**: no LangChain or LangGraph, no planner, no tool-calling loop. It has one data-driven branch and at most one corrective regeneration.

## Security

- **Authentication:** passwords are hashed with bcrypt (cost 12). Session tokens are 256-bit random values stored as SHA-256 hashes and sent in an httpOnly cookie, which is `Secure` over HTTPS. Each session is checked against the database on every request.
- **Firm isolation (BR-008):** every route handler calls `resolve_lawyer(request)` first, and every query filters by firm in SQL. A request for another firm's record returns `404`, not `403`, so it doesn't reveal that the record exists.
- **Rate limiting:** per-IP budgets on the whole API. Failed logins are limited per IP and email and per email, counting failures only, so a stranger can't lock an account out. A shared proxy secret stops callers from spoofing their IP with a forged `X-Forwarded-For` header.
- **Uploads:** a size limit (25 MB by default) and a check of the file's magic bytes against the claimed type. DOCX files are also checked for zip bombs.
- **HTTP hardening:** CORS restricted to the frontend's origin (other origins get `403`), `Cache-Control: private, no-store` on API responses, a strict Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, `no-referrer` and HSTS over HTTPS.
- **Reduced attack surface:** the OpenAPI docs and the internal AI routes are off unless explicitly enabled.

## Technology stack

| Area | Technology |
|---|---|
| Frontend | Next.js 15 · React 19 · TypeScript (strict) · pnpm |
| Backend | Python 3.13 · FastAPI · Uvicorn · SQLAlchemy Core (raw `text()` SQL) |
| Database | PostgreSQL 16 · `pgvector` (`vector(384)`) · Postgres full-text search |
| Migrations | Drizzle ORM and Drizzle Kit (TypeScript) |
| LLM | Google Gemini (`gemini-3.5-flash-lite`, with `gemini-3.1-flash-lite` as fallback) through the `openai` SDK |
| Embeddings | `fastembed` on ONNX Runtime · `all-MiniLM-L6-v2` |
| OCR | RapidOCR (PP-OCR models on ONNX Runtime, CPU) |
| Document parsing | `pypdf` · `pdfplumber` · `python-docx` · `cryptography` (for AES-encrypted PDFs) · Pillow |
| Authentication | `bcrypt` and SHA-256 session tokens (self-hosted) |
| Testing | pytest · FastAPI `TestClient` · Playwright |
| Deployment | Vercel (frontend) · Google Cloud Run (backend, Docker) |

The backend has **no PyTorch dependency**. Moving embeddings and OCR to ONNX Runtime reduced the container image from about 1.7 GB to about 0.7 GB unpacked.

## Repository structure

```
.
├── frontend/                 Next.js app (UI only)
│   ├── app/                  Routes: dashboard, clients, matters, search, notifications, account, firm, auth
│   ├── components/           Shared UI components
│   └── lib/api/              Backend client helpers
├── backend-python/           FastAPI backend (auth, CRUD and AI)
│   ├── app/
│   │   ├── domain/           Business rules, chunking, citation verification
│   │   ├── application/      Services and Protocol ports
│   │   ├── infrastructure/   Persistence, LLM, embeddings, OCR, storage, rate limiting
│   │   └── web/              API routers and the composition root
│   ├── tests/                pytest suite: domain, application, infrastructure, web
│   └── Dockerfile            Production image (Cloud Run)
├── database/                 Drizzle schema, migrations and seed templates
├── tests/                    Playwright end-to-end tests
├── diagrams/                 Architecture diagrams (PNG, SVG and generator scripts)
├── docker-compose.yml        Local PostgreSQL 16 with pgvector
└── 01–08 *.md                Design documents (see Documentation)
```

## Getting started

### Prerequisites

- [Docker](https://www.docker.com/), to run PostgreSQL with `pgvector`
- [Node.js](https://nodejs.org/) 20 or later, and [pnpm](https://pnpm.io/) (`npm install -g pnpm`)
- [Python](https://www.python.org/) 3.13
- A **Google Gemini API key**. The free tier from [Google AI Studio](https://aistudio.google.com/) is enough for development.

> [!WARNING]
> Google may use prompts sent on the Gemini free tier to improve its products. Use sample documents only, never real client data.

### 1. Clone the repository

```bash
git clone https://github.com/<your-username>/legal-ai-assistant.git
cd legal-ai-assistant
```

### 2. Start the database

```bash
docker compose up -d        # PostgreSQL 16 with pgvector, bound to 127.0.0.1:5432

# Enable the vector extension (once)
docker compose exec postgres psql -U legal_ai -d legal_ai_assistant \
  -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

### 3. Apply migrations and seed templates

```bash
cd database
pnpm install
echo "DATABASE_URL=postgresql://legal_ai:legal_ai_dev_password@localhost:5432/legal_ai_assistant" > .env.local
pnpm db:migrate

# Seed the built-in draft templates
docker compose exec -T postgres psql -U legal_ai -d legal_ai_assistant < seed-templates.sql
```

### 4. Start the backend (port 8080)

```bash
cd backend-python
python -m venv .venv
source .venv/bin/activate          # Windows (Git Bash): source .venv/Scripts/activate
pip install -r requirements.txt

echo "GOOGLE_API_KEY=your-key-here" > .env

uvicorn app.main:app --port 8080 --reload
```

The first ingestion or chat request downloads the embedding model (about 87 MB) into `backend-python/.model-cache/`. The OCR models ship inside the `rapidocr` package. The hourly deadline-reminder scan starts with the server.

### 5. Start the frontend (port 3000)

```bash
cd frontend
pnpm install
cp .env.local.example .env.local   # points the app at http://localhost:8080
pnpm dev
```

Open **http://localhost:3000**. Register a firm, create a Client and a Matter, upload a document, and ask a question once it shows as ready.

> [!TIP]
> On a machine with about 8 GB of RAM, start the frontend with a smaller heap: `NODE_OPTIONS="--max-old-space-size=512" pnpm dev`.

### Common commands

| Task | Command | Run from |
|---|---|---|
| Start the frontend | `pnpm dev` | `frontend/` |
| Type-check the frontend | `pnpm typecheck` | `frontend/` |
| Start the backend | `uvicorn app.main:app --port 8080 --reload` | `backend-python/` |
| Run the backend tests | `pytest` | `backend-python/` |
| Generate a migration | `pnpm db:generate` | `database/` |
| Apply migrations | `pnpm db:migrate` | `database/` |
| Browse the data | `pnpm db:studio` | `database/` |
| Run the end-to-end tests | `pnpm test:e2e` | `tests/` |

## Configuration

### Backend (`backend-python/.env`)

Settings are loaded in [`app/infrastructure/config.py`](backend-python/app/infrastructure/config.py). Only `GOOGLE_API_KEY` is required.

| Variable | Default | Purpose |
|---|---|---|
| `GOOGLE_API_KEY` | none (required) | Gemini API key |
| `DATABASE_URL` | local Docker database | PostgreSQL connection string |
| `LLM_CHAT_MODELS` | `gemini-3.5-flash-lite,gemini-3.1-flash-lite` | Models to try, in order; the next is used after a 429 |
| `LLM_BASE_URL` | Gemini's OpenAI-compatible endpoint | LLM API base URL |
| `STORAGE_DIR` | `<repo>/uploads` | Where uploaded files are stored |
| `EMBEDDING_CACHE_DIR` | `backend-python/.model-cache` | Embedding model cache |
| `FRONTEND_ORIGIN` | `http://localhost:3000` | The only origin allowed by CORS |
| `SECURE_COOKIES` | `true` when `FRONTEND_ORIGIN` uses HTTPS | Sets the `Secure` flag on the session cookie |
| `MAX_UPLOAD_BYTES` | `26214400` (25 MB) | Upload size limit |
| `MAX_JSON_BODY_BYTES` | `1048576` (1 MB) | JSON body size limit |
| `RATE_LIMIT_ENABLED` | `true` | Turn off for local load or end-to-end runs |
| `TRUSTED_PROXY_SECRET` | empty | Must match the frontend's `BACKEND_PROXY_SECRET` in production |
| `EXPOSE_API_DOCS` | `false` | Serve `/docs` and `/openapi.json` (local debugging only) |
| `EXPOSE_INTERNAL_AI_ROUTES` | `false` | Mount the unauthenticated ingestion and chat routes (debugging only) |

### Frontend (`frontend/.env.local`)

| Variable | Purpose |
|---|---|
| `JAVA_API_URL` | Backend URL for Server Components (server-side only) |
| `NEXT_PUBLIC_JAVA_API_URL` | Backend URL for client components |
| `BACKEND_PROXY_SECRET` | Production only; server-side only. Same value as the backend's `TRUSTED_PROXY_SECRET` (for example, from `openssl rand -hex 32`). |

The `JAVA_` prefix is left over from the earlier Spring Boot backend. These variables point at the Python backend.

## Testing

```bash
# Backend: domain, application, infrastructure and web tests (PostgreSQL must be running)
cd backend-python && pytest

# End-to-end: Playwright, with the frontend and backend running
cd tests
pnpm install
pnpm exec playwright install
pnpm test:e2e
```

The backend has more than 300 pytest tests, organised to mirror `app/`:

- **Domain tests** are plain unit tests of the business rules.
- **Application tests** use hand-written in-memory fakes that implement the Protocol ports, rather than mocks.
- **API tests** use FastAPI's `TestClient` against a real PostgreSQL database. Ingestion is replaced by a recorder, so no model is loaded.

The testing rules:

- Every business rule (BR-001 to BR-009) has at least one test proving that it is enforced.
- Every API endpoint has a happy-path test and a cross-firm isolation test, which expects `404`.
- AI answers are never checked against exact text, because they aren't deterministic. Tests check structure instead: a citation exists and points to a real document, a below-threshold question never reaches the LLM, and an unverifiable citation is removed or regenerated.

## Deployment

The project is set up for:

- **Frontend on Vercel.** The browser calls `/api` on the frontend's own origin, and a rewrite in `next.config.ts` forwards it to the backend. This keeps the session cookie first-party.
- **Backend on Google Cloud Run.** It is built from [`backend-python/Dockerfile`](backend-python/Dockerfile) on `python:3.13-slim`. The embedding and OCR models are downloaded at build time, so a cold start doesn't fetch them.

For production:

- Set `FRONTEND_ORIGIN` to the deployed frontend URL.
- Set `TRUSTED_PROXY_SECRET` on the backend and `BACKEND_PROXY_SECRET` on the frontend to the same random value.
- Point `DATABASE_URL` at a PostgreSQL 16 instance with `pgvector`.

> [!NOTE]
> The `/api` rewrite in `next.config.ts` is fixed when the frontend is **built**, while Server Components read `JAVA_API_URL` when it **runs**. Set both to the same backend URL, or every page will redirect to the login screen.

## Project status and roadmap

The build history is in [`07-Build-Plan.md`](07-Build-Plan.md).

| Version | Scope | Status |
|---|---|---|
| V0.1 | Walking skeleton: self-hosted authentication and the first Client round trip | ✅ Done |
| V0.2 | Clients and Matters | ✅ Done |
| V0.3 | Document ingestion: extraction, OCR, chunking, embedding | ✅ Done |
| V0.4 | AI chat: hybrid retrieval, grounded generation, citation verification | ✅ Done |
| V0.5 | Deadlines and notifications | ✅ Done |
| V0.6 | Search across Clients and Matters | ✅ Done |
| V0.7 | Firm invitations | ⏸️ Deferred |
| V0.8 | Draft generation | ✅ Done |
| — | Backend consolidated from Java to Python; PyTorch removed; LLM moved to Gemini; security hardening | ✅ Done |

Planned, not yet built:

- [ ] Cloudflare R2 storage (the `StorageService` interface is ready for it)
- [ ] A job queue for ingestion retries
- [ ] OCR for scanned, image-only PDFs
- [ ] An approximate-nearest-neighbour index on the embedding column, and a cross-encoder reranker
- [ ] A map-reduce path for very large Matters
- [ ] Email delivery for deadline reminders
- [ ] Real DOCX and PDF output for generated drafts
- [ ] Firm invitations (V0.7)
- [ ] A formal evaluation set for the RAG pipeline

## Known limitations

- **Scanned, image-only PDFs are not ingested.** They have no text layer, so the Document ends as `failed`. Standalone image uploads are OCR'd.
- **Citation checking is not fact-checking.** `verify_citations()` confirms that each factual sentence cites a chunk that was actually retrieved. It does not confirm that the chunk supports the claim. The right description is "grounded in retrieved evidence", not "free of hallucinations".
- **Cross-references are not followed.** A line such as "see Section 8.2" is not resolved to that section.
- **Answers are not streamed.** The typing effect is an animation over a complete response.
- **Broad questions about very large Matters (over about 400K characters) are best effort.** The answer says when this applies (`full_context = false`).
- **Latency:** questions that send the whole Matter to the model have taken 10 to 15 seconds; narrow questions take 2 to 7 seconds.
- **Gemini free-tier limits:** each model allows about 250K input tokens per minute, so a few full-context questions in a row on a large Matter can be rate-limited.
- **Rate limits are kept in memory per instance.** With several Cloud Run instances, each instance has its own budget.
- **Some Playwright specs predate the latest UI redesign** and need updated selectors.
- **Generated drafts are plain text,** not DOCX or PDF.

## Documentation

The numbered documents at the repository root are the design record:

| Document | Contents |
|---|---|
| [`01-Charter-and-Discovery.md`](01-Charter-and-Discovery.md) | Problem statement, users and scope |
| [`02-Requirements.md`](02-Requirements.md) | Functional and non-functional requirements, business rules (BR-xxx), acceptance criteria |
| [`03-UX-Product-Design.md`](03-UX-Product-Design.md) | 16 screens, information architecture, user journeys |
| [`04-Design-System.md`](04-Design-System.md) | Typography, colour and component tokens |
| [`05-System-Architecture.md`](05-System-Architecture.md) | Modules, schema, API and authentication flow |
| [`06-AI-Architecture.md`](06-AI-Architecture.md) | Ingestion, retrieval, grounding rules and failure modes |
| [`07-Build-Plan.md`](07-Build-Plan.md) | Versioned build history |
| [`08-Technology-Decision-Log.md`](08-Technology-Decision-Log.md) | Each technology decision, dated, with the experiment behind it |
| [`RAG-Pipeline-Development-History.md`](RAG-Pipeline-Development-History.md) | How the RAG pipeline evolved, including each real bug and fix |
| [`CLAUDE.md`](CLAUDE.md) | Coding conventions and a running list of known pitfalls |

## License and disclaimer

This repository doesn't include a license yet, so all rights are reserved by the author. Add a `LICENSE` file before accepting outside contributions or allowing reuse.

This is a portfolio and learning project. It is **not** a production legal system, it does **not** provide legal advice, and it makes no guarantee of accuracy or completeness. Don't rely on it for real casework.
