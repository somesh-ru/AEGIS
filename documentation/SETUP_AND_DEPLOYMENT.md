# AEGIS Setup, Benchmarks & Deployment Guide

## 1. Local Development
1. Python 3.11+ with `uv` or `venv`:
   - Install slim stack: `pip install -r backend/requirements.txt pytest uvicorn`
   - Install full research stack (PyTorch, PyTorch Geometric, FAISS, PostgreSQL, Redis, OpenTelemetry): `pip install -r requirements.txt`
   - AEGIS auto-detects optional backends at runtime and honestly reports them at `GET /api/system/capabilities`.
2. Copy `.env.example` to `.env` and optionally supply `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GEMINI_API_KEY`. When unset, AEGIS runs completely offline using deterministic AST-verified repair transforms (`local_ast_repair`).

## 2. Docker Compose Deployment
```bash
docker compose up --build
```
Starts PostgreSQL 16, Redis 7, FastAPI backend (`:8000`), and Nginx-served React dashboard (`:5173`).

## 3. Vercel Deployment
`vercel.json` configures **Vercel Services** (Beta) to build both:
- `frontend` (`root: "frontend"`, Vite React SPA)
- `backend` (`root: "backend"`, FastAPI `main:app`)

Rewrites route `/api/(.*)` to the FastAPI backend and `/(.*)` to the React SPA.

## 4. Known Runtime Notes
- On serverless environments where Docker daemon is unavailable, `verification` automatically selects `isolated_subprocess` mode using an ephemeral `tempfile.TemporaryDirectory()` copy and reports this explicitly in the API response and UI.
- When `torch_geometric` or `faiss` are omitted from slim deployments, AEGIS runs mathematically equivalent `numpy_gcn` and `numpy_exact_cosine` engines.
