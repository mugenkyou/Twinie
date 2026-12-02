"""MCP adapter subpackage for CausalTwin."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from twinie.integrations.mcp.session import SessionRegistry


def __getattr__(name: str) -> Any:
    if name == "SessionRegistry":
        from twinie.integrations.mcp.session import SessionRegistry

        return SessionRegistry
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = ["SessionRegistry"]
