"""Local-only routing decisions. No model, network or tool authority."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from .assistant_protocol import utf16_length


PRIVATE = re.compile(
    r"(?i)\b(my|mine|our|remember|recall|earlier|previous|above|password|secret|token|private|"
    r"confidential|credential|api[_ -]?key|client|invoice|attached|attachment|workspace|"
    r"repository|email|calendar|contact|passphrase|personal|source code)\b"
    r"|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|[A-Za-z]:[\\/]|(?:sk|ghp)[_-][\w-]+"
    r"|\\\\[^\\\s]+\\|(?:^|\s)/(?:home|users|mnt|var)/|file://|\x60{3}|-----BEGIN "
    r"|\b(?:\d[ -]?){10,}\b"
)
REASONING = re.compile(
    r"(?i)\b(compare|design|review|trade[- ]?offs?|strategy|evaluate|plan|architecture|"
    r"optimi[sz]e|prove|diagnose|critique|analyse|analyze|synthesi[sz]e|reason through)\b"
)


def sensitive(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text)
    cleaned = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    return bool(PRIVATE.search(cleaned))


def remote_eligible(prompt, contexts, memories, options):
    return (options["intent"] == "chat" and utf16_length(prompt) <= 2048
            and options["style"] == {"tone": "warm", "length": "balanced", "language": "auto"}
            and not (contexts or memories or options["history"] or sensitive(prompt)))


@dataclass(frozen=True)
class Route:
    provider: str
    complexity: str
    reason: str


def choose_route(mode, prompt, contexts, memories, options) -> Route:
    """Filter private requests before any provider selection or history trimming."""
    complex_task = (bool(REASONING.search(prompt)) or len(prompt) > 640
                    or prompt.count("?") > 1 or len(contexts) > 1)
    complexity = "advanced" if complex_task else "routine"
    eligible = remote_eligible(prompt, contexts, memories, options)
    selection = options["route"]
    if mode == "cloud":
        if not eligible or selection == "local":
            return Route("blocked", complexity, "private_cloud_turn")
        return Route("cloud", complexity, "configured")
    if mode == "hybrid" and eligible and selection != "local":
        if selection == "hybrid" or complex_task:
            return Route("hybrid", complexity, "explicit_hybrid" if selection == "hybrid" else "advanced")
    return Route("local", complexity, "local_route" if eligible else "private_context")
