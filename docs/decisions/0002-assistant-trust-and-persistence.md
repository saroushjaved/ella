# ADR 0002: Assistant trust and persistence boundary

## Status

Accepted for Core Assistant v1.

## Decision

ELLA will add a dedicated conversational assistant without granting the model direct access to the library database, filesystem, desktop services, or LocalForge controls. The Qt desktop remains the authority for retrieval, persistence, memory approval, and execution handoff. A separately owned Python endpoint will receive only bounded user text, approved memories, and excerpt records chosen by deterministic desktop code.

Library text and model output are untrusted data. Neither can authorize tools, mutate durable memory, select an execution command, or confirm a run. Citations are valid only when they reference an excerpt supplied with the request and retain its file ID, passage ordinal, locator, and content hash.

Local inference is the default. Cloud inference is disabled until the user explicitly configures it and selects it for a conversation; local failure never triggers cloud fallback. Credentials belong in the existing secure-storage boundary, and prompts, excerpts, memories, credentials, paths, and raw model output are excluded from diagnostics.

Conversations, terminal messages, validated citations, memory suggestions, approved memories, execution drafts, and safe activity records are stored in the desktop library database. Suggestions do not become memories until explicit approval. Approved memories remain until edited or deleted. Execution drafts contain objective and provenance only; they must enter the existing Execution page and pass a fresh authenticated, version-bound confirmation before LocalForge can run.

## Consequences

- The assistant endpoint can be replaced or stopped without changing database authority.
- Backup and restore naturally preserve assistant state because the SQLite snapshot is authoritative; knowledge export also contains a structured `assistant.json` copy.
- Real LocalForge execution remains opt-in preview and its M11 qualification is independent of assistant release acceptance.
- Voice, external connectors, proactive automation, and cross-platform packaging remain outside Core Assistant v1.
