# n8n workflows

Pinned n8n image: `n8nio/n8n:3.7.6`.

Workflows:

- `ingest-chapter`
- `plan-chapter`
- `tutor-turn`
- `evaluate-answer`
- `close-session`

Production webhooks: `http://n8n:5678/webhook/<name>` on the private Compose network.

Authentication: header `X-Tuition-Token` must match `N8N_WEBHOOK_TOKEN`.

On app startup the backend waits for n8n, creates the local owner if needed, imports these JSON files, and activates them.

Manual import:

1. Enable loopback admin: `docker compose -f docker-compose.yml -f docker-compose.n8n-admin.yml up -d`
2. Open http://127.0.0.1:5678
3. Import each JSON file and activate.

Execution data retention is disabled so raw student answers are not stored in n8n logs.

Sample payload:

```json
{
  "sessionId": "SESSION",
  "turnId": "TURN",
  "stateVersion": 2,
  "intent": "continue",
  "correlationId": "CORR",
  "idempotencyKey": "CORR"
}
```

```mermaid
flowchart LR
  App[FastAPI classroom] -->|authenticated webhook| N8N[n8n]
  N8N -->|internal token| App
  N8N --> Ollama[Ollama GPU]
  App --> Qdrant[Qdrant]
  App --> Speech[Speech GPU]
```
