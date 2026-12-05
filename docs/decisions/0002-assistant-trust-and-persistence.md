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

## Initial protocol

The first endpoint is deterministic and model-free. A desktop-owned Python subprocess communicates through inherited standard-I/O pipes using protocol version 1 and newline-delimited JSON frames capped at 65,536 bytes. Requests are limited to `hello`, `chat`, `cancel`, and `shutdown`. Chat accepts at most 8,192 prompt characters, 12 excerpts of 4,096 characters, and 10 approved memories of 1,024 characters. Nested records use exact key sets and cannot carry paths, commands, provider credentials, confirmation state, or arbitrary arguments.

The endpoint returns correlated acceptance, ordered answer chunks, cancellation acknowledgement, and one terminal success/failure/cancelled result. The desktop caps the assembled answer at 16,384 characters and accepts citations only for excerpt IDs supplied in that request. Timeout, malformed/oversized frames, correlation errors, invalid ordering, disconnect, and shutdown fail closed. This fake lifecycle does not access the network, database, filesystem, model runtime, or LocalForge conductor.

Provider selection is explicit and persistent. `simulation` is the default; `local` accepts only an HTTP(S) loopback URL and fixed model identity, while `cloud` uses only the fixed OpenAI Responses destination and a Windows-protected API key. The key is injected only into the owned child environment and removed by that process after startup. Provider failures terminate the request and never select another provider. Both adapters require strict JSON answers and reject unknown or duplicate citation IDs before results cross back to Qt.
