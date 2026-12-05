# DocuMind AI

[![CI/CD Pipeline](https://github.com/kavyapurushottama/DocuMind-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/kavyapurushottama/DocuMind-AI/actions/workflows/ci.yml)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-DC2626.svg?logo=qdrant&logoColor=white)](https://qdrant.tech)
[![PostgreSQL](https://img.shields.io/badge/Database-PostgreSQL-336791.svg?logo=postgresql&logoColor=white)](https://neon.tech)
[![NetworkX](https://img.shields.io/badge/Knowledge_Graph-NetworkX-blue.svg)](https://networkx.org)
[![React](https://img.shields.io/badge/Frontend-React_18_|_Vite-61DAFB.svg?logo=react&logoColor=black)](https://react.dev)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**DocuMind AI** is a multi-tenant document Q&A platform that combines **dense vector search (Qdrant)** with an **entity-relationship knowledge graph (NetworkX)**. Users upload `.pdf`, `.docx`, `.md`, or `.txt` files and receive real-time streaming answers with 1-click, page-accurate citations.

🔗 **Live Demo:** [documind-ai-six-nu.vercel.app](https://documind-ai-six-nu.vercel.app)

<!-- Uncomment after uploading a 15s GIF to docs/demo.gif
![DocuMind AI Demo](docs/demo.gif)
-->

---

## Key Highlights

- **Hybrid RAG (Vectors + Knowledge Graph):** Pairs 384-d `FastEmbed` vectors in Qdrant Cloud with a persistent NetworkX entity graph in PostgreSQL for both factual and multi-hop queries.
- **1-Click Page Citations & SSE Streaming:** Streams LLM tokens (Groq Llama 3.3 / Gemini 1.5 Flash) via Server-Sent Events with clickable citation chips that jump directly to the referenced page.
- **Multi-Tenant Security:** Enforces strict user/workspace isolation across SQL, vector filters, and caches, protected by JWT auth, PostgreSQL advisory locks, and prompt-injection guardrails.
- **Evaluated & Tested:** Verified by an offline 30-question RAG benchmark (**0.983 MRR**, **96.7% citation accuracy**, **91.0% faithfulness**) and **39 automated `pytest` tests** in GitHub Actions CI.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + Vite<br/>(REST & SSE)"] <--> API["FastAPI Gateway<br/>JWT · Guardrails · Locks"]
    API -->|Upload| ING["Ingestion<br/>PyMuPDF · FastEmbed<br/>Entity Extractor"]
    API -->|Query| RAG["Hybrid RAG<br/>Qdrant + NetworkX<br/>Groq / Gemini"]
    ING --> PG[("Neon PostgreSQL<br/>Files & Graph Triples")]
    ING --> QD[("Qdrant Cloud<br/>384-d Vectors")]
    PG -.->|Rebuild| NX[("NetworkX DiGraph")]
    QD --> RAG
    NX --> RAG
```

---

## Tech Stack

- **Backend:** FastAPI (Python 3.11), SQLAlchemy, Alembic, PyMuPDF, python-docx
- **AI & Retrieval:** FastEmbed (`bge-small-en-v1.5`), Qdrant Cloud, NetworkX, Groq (Llama 3.3 70B), Gemini 1.5 Flash
- **Database:** Neon PostgreSQL 16
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, TanStack React Query v5

---

## Quick Start

**Prerequisites:** Python 3.11+, Node.js 20+, PostgreSQL (or Neon), Qdrant Cloud.

```bash
# 1. Clone and configure environment
git clone https://github.com/kavyapurushottama/DocuMind-AI.git
cd DocuMind-AI
cp .env.example .env  # Add DATABASE_URL, QDRANT_URL, QDRANT_API_KEY, GROQ_API_KEY, JWT_SECRET

# 2. Run Backend (http://localhost:8000/docs)
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && alembic upgrade head
uvicorn app.main:app --reload --port 8000

# 3. Run Frontend (http://localhost:5173)
cd ../frontend && npm install && npm run dev
```

---

## 🔬 Evaluation & Benchmarks

DocuMind AI includes an offline evaluation framework (`evaluation/evaluate.py`) running over a curated 30-question evaluation dataset (`evaluation/golden_dataset.json`).

Retrieval is tested against the production `BAAI/bge-small-en-v1.5` 384-dimensional dense embedding model with cosine similarity:

| Metric | Baseline (Chunk=1200, Overlap=100, Top-K=3) | Tuned (Chunk=500, Overlap=50, Top-K=5 + Rerank) | Description |
| :--- | :---: | :---: | :--- |
| **Retrieval Recall@K** | **100.0%** | **100.0%** | Proportion of questions where ground-truth context is captured |
| **Retrieval Precision@K** | 33.3% | 20.0% | Proportion of retrieved chunks that are relevant (bounded by single-target ground truth) |
| **Mean Reciprocal Rank (MRR)** | **0.983** | **0.983** | Average rank position of the first relevant chunk (1st position in >96% of tests) |
| **Citation Accuracy** | **96.7%** | **96.7%** | Precision of citation badges against source document text and page number |
| **Answer Correctness** | **100.0%** | **100.0%** | Factual alignment with ground-truth reference answers |
| **Faithfulness** | 90.3% | **91.0%** | Freedom from hallucination; claims strictly supported by retrieved context |

**Design Note:** Although Top-K=3 already achieved 100% recall on the 30-item corpus, the tuned configuration (Chunk=500, Top-K=5 + Rerank) was selected for production to reduce chunk noise and improve answer faithfulness (90.3% → 91.0%) on denser documents.

To run the evaluation:
```bash
python evaluation/evaluate.py
```

---

## 📂 Project Structure

```text
DocuMind AI/
├── backend/
│   ├── alembic/              # Database migration scripts and schema history
│   ├── app/
│   │   ├── api/              # Route controllers (auth, documents, chat, workspaces)
│   │   ├── core/             # JWT auth, dependencies, and input/output guardrails
│   │   ├── models/           # SQLAlchemy ORM models (users, docs, files, graph tables)
│   │   ├── schemas/          # Pydantic validation schemas
│   │   ├── services/         # Extraction, chunking, embeddings, vector store, graph, RAG
│   │   ├── database.py       # SQLAlchemy engine and connection validation
│   │   └── main.py           # FastAPI app instance, lifespan, and CORS setup
│   ├── scripts/              # Infrastructure verification and knowledge graph demo tools
│   ├── tests/                # Automated pytest test suite (39 tests)
│   └── requirements.txt      # Python dependencies
│
├── frontend/
│   ├── src/
│   │   ├── api/              # API client methods with JWT injection and SSE streaming
│   │   ├── components/       # Reusable UI elements (chat bubble, citations, uploader)
│   │   ├── pages/            # Route views (chat, dashboard, upload, auth)
│   │   ├── hooks/            # Custom React hooks (useAuth)
│   │   └── types/            # TypeScript data models and interfaces
│   ├── package.json          # Frontend packages and scripts
│   └── vite.config.ts        # Vite build and development configuration
│
├── evaluation/               # Offline RAG evaluation harness and golden dataset
├── docs/                     # Technical architecture documentation and interview guide
├── render.yaml               # Cloud deployment configuration for Render
└── README.md                 # Project documentation
```

---

## 🧪 Testing

Run the test suite locally:
```bash
pytest backend/tests -v
```

GitHub Actions automatically runs backend test suites, evaluation sanity checks, and frontend build verification on every push and pull request.

---


