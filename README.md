# CogniWinX AI Backend 🧠

![CogniWinX AI Banner](https://via.placeholder.com/1200x300.png?text=CogniWinX+AI+-+Enterprise+GraphRAG)

> **Multi-Modal Knowledge Graph Synthesis for Enterprise Compliance**

CogniWinX AI is an enterprise-grade backend built with FastAPI, Neo4j, Qdrant, and Google Gemini. It automates the ingestion, chunking, and semantic extraction of enterprise compliance documents, transforming them into a unified, high-precision Knowledge Graph (GraphRAG).

## 🚀 Features

* **Multi-Modal Ingestion**: Upload PDF, Word, Excel, CSV, Images, and Audio.
* **Intelligent Chunking**: Smart semantic chunking with overlapping context boundaries.
* **GraphRAG Architecture**: Merges Vector Search (Qdrant) with Knowledge Graph traversal (Neo4j) for highly grounded AI answers.
* **Gemini 2.0 Integration**: Uses Google's Gemini models for both entity extraction and high-confidence query synthesis.
* **Enterprise Security**: JWT authentication via Firebase Admin SDK.
* **Production-Ready Performance**: Asynchronous database pooling, cron-based queue processing, and dynamic concurrency limits (semaphores) for API rate-limiting.
* **Analytics**: Real-time counters utilizing decoupled Firestore caches for instant UI loading.

---

## 🏗 System Architecture

```mermaid
graph TD
    Client((Client App))
    API[FastAPI Gateway]
    Auth[Firebase Auth]
    FS[(Firestore Data/Jobs)]
    Cron[Async Cron Scheduler]
    Worker[Ingestion Worker]
    Gemini{Google Gemini 2.0}
    Neo[(Neo4j Graph)]
    Qd[(Qdrant Vector DB)]

    Client -->|JWT Bearer| API
    API -->|Validate Token| Auth
    API -->|Create Upload Job| FS
    Cron -->|Poll Pending Jobs| FS
    Cron -->|Dispatch| Worker
    
    Worker -->|1. Parse & Chunk| Worker
    Worker -->|2. Generate Embeddings| Qd
    Worker -->|3. Extract Entities/Relationships| Gemini
    Worker -->|4. Push Knowledge Graph| Neo
    
    API -->|User Queries| Neo & Qd
    API -->|Synthesize Final Answer| Gemini
```

---

## 🔄 Parallel Processing Flow (GraphRAG Pipeline)

The backend ingestion pipeline scales through asynchronous worker batches:

```mermaid
sequenceDiagram
    participant Worker as Ingestion Worker
    participant Gemini as Gemini AI
    participant Qd as Qdrant
    participant Neo as Neo4j

    Worker->>Worker: Parse multi-modal document
    Worker->>Worker: Intelligent Text Chunking
    Worker->>Qd: Upsert Vector Embeddings (Async)
    Worker->>Gemini: Extract Entities & Relationships (Concurrent Semaphore)
    Gemini-->>Worker: JSON Graph Subgraph
    Worker->>Neo: Merge Subgraph Nodes & Edges (ACID)
    Worker->>Firestore: Mark Job Completed & Update Analytics
```

---

## 🛠 Tech Stack

* **Framework:** FastAPI (Python 3.13)
* **Databases:** Neo4j (Graph), Qdrant (Vector), Firestore (Metadata/State)
* **AI/LLM:** Google Gemini 2.0 Flash (`google-genai` SDK)
* **Embeddings:** `BAAI/bge-small-en-v1.5` via `sentence-transformers`
* **Concurrency:** `asyncio`, `uvicorn`, `apscheduler`
* **Logging:** `structlog`

---

## 📁 Folder Structure

```text
src/
├── app.py                  # FastAPI assembly, lifespan, exception handlers
├── config/                 # Env vars, DB singletons, Gemini client
├── middleware/             # Rate limiters, custom errors, CORS, security headers
├── modules/                # API Routers (Auth, Documents, Graph, Analytics, Health)
├── repositories/           # Firestore abstractions (Jobs, Stats)
├── services/               # Background workers, cron jobs, file parsing
└── utils/                  # Ownership validators, helper methods
```

---

## ⚙️ Installation & Running Locally

1. **Clone the repository:**
   ```bash
   git clone https://github.com/AtharvCodingHub-888/CogniWinX-AI-Backend.git
   cd CogniWinX-AI-Backend
   ```
2. **Create a virtual environment:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```
3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```
4. **Environment Variables:**
   Copy `.env.example` to `.env` and fill in your credentials.
   ```bash
   cp .env.example .env
   ```
5. **Run the server:**
   ```bash
   python run_backend.py
   ```
   *The server will start on `http://0.0.0.0:8000`.*

---

## 🚀 Render Deployment

This repository is optimized for one-click deployment on [Render](https://render.com/).

### Deployment Steps:
1. Connect this GitHub repository to Render as a **Web Service**.
2. **Environment:** Python 3
3. **Build Command:** `pip install -r requirements.txt`
4. **Start Command:** `uvicorn src.main:app --host 0.0.0.0 --port $PORT`
5. **Environment Variables:** Copy all the secure keys from your `.env` file into the Render dashboard.

The `render.yaml` and `Procfile` are included for automatic Configuration-as-Code deployment. The application uses `os.environ.get("PORT")` and dynamically binds to `0.0.0.0`.

---

## 📚 API Documentation

Once the server is running, visit `/docs` or `/redoc` for the interactive OpenAPI documentation.

### Core Endpoints:
* `GET /health` - System health and component status.
* `GET /ready` - Deep readiness probe (returns 200 or 503).
* `POST /api/v1/auth/session` - Convert Firebase token to JWT.
* `POST /api/v1/upload` - Submit documents to the ingestion queue.
* `GET /api/v1/graph/schema` - Retrieve full Neo4j node/edge taxonomy.
* `POST /api/v1/query` - Perform a GraphRAG multi-modal search.
* `GET /api/v1/analytics/stats` - Cached latency-free dashboard metrics.

---

## 📊 Knowledge Graph & Vector Search Architecture

### Neo4j (Graph)
* Entities (Nodes) and Relationships (Edges) are extracted using Gemini.
* Supports high-hop semantic traversals (e.g., "Which regulation affects this specific department policy?").

### Qdrant (Vector DB)
* Uses `BAAI/bge-small-en-v1.5` (384d) for dense vector search.
* Maps textual chunks directly to their originating Document UUIDs for precise citation grounding.

### GraphRAG Synthesis
When a user queries the AI, the backend:
1. Conducts a dense vector search across Qdrant.
2. Extracts related nodes from Neo4j.
3. Injects both into a Gemini context window for Hallucination-Guarded final synthesis.

---

## 🔐 Security & Authentication

* **Firebase Admin SDK:** Validates Google login tokens on the backend.
* **Custom JWTs:** Issues short-lived (`15m`) symmetric JWTs to the frontend.
* **CORS & Security Headers:** Enforced strictly via FastAPI Middleware (`X-Content-Type-Options`, `X-XSS-Protection`).
* **Rate Limiting:** IP-based request throttling using `slowapi`.

---

## ⚡ Performance Optimizations

* **Analytics Caching:** Dashboard queries hit a decoupled Firestore `user_stats` incremental counter (reducing 3.2s queries to 146ms).
* **Semaphore Quota Limits:** Limits concurrent Gemini API calls (`asyncio.Semaphore(2)`) to prevent `429 RESOURCE_EXHAUSTED` quotas.
* **Async Drivers:** Uses purely async operations for Qdrant and Neo4j.

---

## 📄 License

This project is proprietary and confidential. Unauthorized copying, distribution, or modification is strictly prohibited.
