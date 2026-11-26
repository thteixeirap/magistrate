"""The agent itself: a deterministic support router, no LLM and no network.

It reads a customer message and picks the tool a real support agent would call, with its
arguments. Being deterministic makes it a stable target for the runner tests and, later, for
the metrics (`builtin.exact_match` compares `output.tool`, and the whole output, with `expected`).
"""

import re
import unicodedata
from collections.abc import Mapping

__all__ = ["TOOLS", "answer", "usage"]

# Checked in order: the first rule with a matching keyword wins.
TOOLS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("cancel_order", ("cancelar", "cancela", "cancelamento", "desistir")),
    ("create_refund", ("reembolso", "estorno", "devolver o dinheiro", "dinheiro de volta")),
    ("track_order", ("rastrear", "rastreio", "onde esta", "chegou", "entrega")),
    ("reset_password", ("senha", "login", "acessar minha conta")),
)
FALLBACK_TOOL = "talk_to_human"

_ORDER_ID = re.compile(r"\b(?:pedido|ordem|compra)\s*(?:n[ºo°.]?\s*)?#?(\d{2,})\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def answer(case_input: Mapping[str, object]) -> dict[str, object]:
    """`{"tool": ..., "args": {...}}` for `case_input["message"]`."""
    message = str(case_input.get("message", ""))
    text = _normalize(message)
    tool = next(
        (name for name, keywords in TOOLS if any(keyword in text for keyword in keywords)),
        FALLBACK_TOOL,
    )
    args: dict[str, object] = {}
    if tool in {"cancel_order", "create_refund", "track_order"} and (
        order := _ORDER_ID.search(text)
    ):
        args["order_id"] = order.group(1)
    if tool == "reset_password" and (email := _EMAIL.search(message)):
        args["email"] = email.group(0)
    return {"tool": tool, "args": args}


def usage(case_input: Mapping[str, object]) -> dict[str, object]:
    """Made-up but deterministic usage, so runs show reported tokens and cost (RUN-04)."""
    input_tokens = len(str(case_input.get("message", "")).split())
    return {"input_tokens": input_tokens, "output_tokens": 8, "cost_usd": input_tokens * 1e-5}
