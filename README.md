# Doxa CV RAG demo

This Python 3.12 project searches CV PDFs and answers questions using the
retrieved CV passages. Each answer should cite the candidate and chunk it used.

## Setup

Install [uv](https://docs.astral.sh/uv/) if needed, then install dependencies:

```powershell
uv sync
```

Put CV PDFs named `CV-*.pdf` in `documents/CVs/`.

Create a `.env` file in the project root (do not commit it). You can copy
`.env.example` and fill in the real values:

```dotenv
LLM_API_KEY=
LLM_BASE_URL=https://ai-gateway.etic-club.com/v1
LLM_MODEL=ai-grid/Qwen/Qwen4-35B-A3B
```

- `LLM_API_KEY`: the key for our club AI gateway.
- `LLM_BASE_URL`: the gateway URL (OpenAI-compatible API).
- `LLM_MODEL`: the model name to use.

The embedding model runs locally (sentence-transformers) and may download on the
first run.

## Commands

Build the full index (all CVs) in `qdrant_storage/`:

```powershell
uv run python -m ai_agent.ingest
```

Build a small test index (only 5 CVs) in `qdrant_test/`:

```powershell
uv run python -m ai_agent.ingest --only CV-0001,CV-0002,CV-0003,CV-0004,CV-0005
```

Run retrieval checks (uses `QDRANT_PATH` if set, otherwise `qdrant_storage/`):

```powershell
$env:QDRANT_PATH="qdrant_test"
uv run python -m ai_agent.verify_rag
```

Run the demo (reads the existing index, does one search, then one grounded answer):

```powershell
$env:QDRANT_PATH="qdrant_test"
uv run python main.py
```

For the full index, remove `QDRANT_PATH` or set it to `qdrant_storage`.

## Notes

- `qdrant_storage/` and `qdrant_test/` are local index folders and are ignored by Git.
- `.env` contains secrets and is ignored by Git.
- The demo does not rebuild the index. If the index is missing or empty, run the
  ingestion command first.

## Doxa assistant (from the ishraq branch)

The merged repo also contains the Doxa action-chatbot starter in `doxa_assistant (2)/`.
See `doxa_assistant (2)/README.md` for its setup, tests and evals.

