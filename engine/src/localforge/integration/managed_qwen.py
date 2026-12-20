"""Authenticated access to the loopback llama-server owned by the desktop."""
from __future__ import annotations

import asyncio
import json
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from localforge.models.openai_compatible import AsyncHttpJsonTransport

from .assistant_provider import AssistantProviderError

WORKER_MODEL = "Qwen3.5-9B-Q4_K_M"


class RejectRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise AssistantProviderError("provider_redirect_denied")


class QwenTransport:
    def __init__(self, base_url: str, token: str):
        self.opener = urllib.request.build_opener(RejectRedirects(), urllib.request.ProxyHandler({}))
        parsed = urlsplit(base_url)
        if (not token or parsed.hostname != "127.0.0.1" or not parsed.port
                or base_url != f"http://127.0.0.1:{parsed.port}/v1"):
            raise AssistantProviderError("invalid_worker_endpoint")
        self.url = base_url
        self.token = token
        # AssistantEngine runs each turn on its own thread. A cancelled turn may
        # still be draining when the next one connects to the same worker.
        self.turn = threading.local()

    def wait_ready(self, cancel):
        self.turn.cancel = cancel
        request = urllib.request.Request(self.url + "/models", headers={
            "Authorization": "Bearer " + self.token,
        })
        deadline = time.monotonic() + 75
        while not cancel.is_set() and time.monotonic() < deadline:
            try:
                with self.opener.open(request, timeout=2) as response:
                    if response.status == 200:
                        data = response.read(65537)
                        if len(data) > 65536:
                            raise AssistantProviderError("worker_identity")
                        try:
                            models = json.loads(data)["data"]
                        except (ValueError, KeyError, TypeError, RecursionError):
                            raise AssistantProviderError("worker_identity") from None
                        if not isinstance(models, list) or not any(
                                isinstance(item, dict) and item.get("id") == WORKER_MODEL for item in models):
                            raise AssistantProviderError("worker_identity")
                        return
            except urllib.error.HTTPError as exc:
                if exc.code != 503:
                    raise AssistantProviderError("worker_unavailable") from None
            except OSError:
                pass
            cancel.wait(0.25)
        raise AssistantProviderError("worker_unavailable")

    def post_json(self, url, *, headers, document, **kwargs):
        if url != self.url + "/chat/completions":
            raise AssistantProviderError("invalid_worker_endpoint")
        system, user = document["messages"]
        excerpts = json.loads(user["content"])["excerpts"]
        citation_schema = {"type": "array", "items": {"type": "string"}}
        instructions = system["content"] + " Keep private memory records out of the answer."
        if excerpts:
            instructions += (
                " Paraphrase the evidence concisely in your own words. Use the exact id field "
                "from each relevant excerpt for citations. If evidence is insufficient, say so and cite the excerpts you checked."
            )
            citation_schema["minItems"] = 1
            citation_schema["maxItems"] = len(excerpts)
            citation_schema["items"]["enum"] = [item["id"] for item in excerpts]
        else:
            citation_schema["maxItems"] = 0
        schema = {"type": "object", "required": ["answer", "citations"],
                  "additionalProperties": False, "properties": {
                      "answer": {"type": "string", "minLength": 1},
                      "citations": citation_schema,
                  }}
        document = {**document, "messages": [{**system, "content": instructions}, user],
                    "response_format": {"type": "json_object", "schema": schema}}
        headers = {**headers, "Authorization": "Bearer " + self.token}
        return asyncio.run(self._generate(url, headers, document, **kwargs))

    async def _generate(self, url, headers, document, *, timeout_seconds, max_response_bytes):
        cancel = self.turn.cancel
        if cancel.is_set():
            raise AssistantProviderError("cancelled")
        transport = AsyncHttpJsonTransport()
        task = asyncio.create_task(transport.post_json(
            url, headers=headers, document=document, max_response_bytes=max_response_bytes,
        ))
        try:
            async with asyncio.timeout(timeout_seconds):
                while not cancel.is_set():
                    done, _ = await asyncio.wait({task}, timeout=0.1)
                    if done:
                        return task.result()
                raise AssistantProviderError("cancelled")
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
