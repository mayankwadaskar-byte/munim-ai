"""Thin Claude wrapper. Every caller has a deterministic fallback, so the demo
runs offline (no key, no network) and never dies on stage.

Set ANTHROPIC_API_KEY (or run `ant auth login`) to switch agents to Claude.
Set MUNIM_OFFLINE=1 to force rule-based mode even when a key is present.
"""
from __future__ import annotations

import base64
import logging
import os
from typing import Type, TypeVar

from pydantic import BaseModel

log = logging.getLogger("munim.llm")
MODEL = os.environ.get("MUNIM_MODEL", "claude-opus-5-5")
T = TypeVar("T", bound=BaseModel)

_client = None
_disabled_reason: str | None = None


def _get_client():
    global _client, _disabled_reason
    if os.environ.get("MUNIM_OFFLINE") == "1":
        _disabled_reason = "MUNIM_OFFLINE=1"
        return None
    has_creds = any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")) \
        or os.path.isdir(os.path.expanduser("~/.config/anthropic"))
    if not has_creds:
        _disabled_reason = "no Anthropic credentials configured"
        return None
    if _client is None and _disabled_reason is None:
        try:
            import anthropic
            _client = anthropic.Anthropic()
            # Constructing the client doesn't validate credentials; a missing
            # credential surfaces on first call and flips us to offline mode.
        except Exception as e:  # noqa: BLE001
            _disabled_reason = f"client init failed: {e}"
    return _client


def mode() -> str:
    return "claude" if _get_client() is not None and _disabled_reason is None else "rules"


def _disable(reason: str):
    global _disabled_reason
    _disabled_reason = reason
    log.warning("Claude disabled, falling back to rules: %s", reason)


def _call_ok(resp) -> bool:
    if resp.stop_reason == "refusal":
        log.warning("Claude declined: %s", getattr(resp, "stop_details", None))
        return False
    return True


def parse(system: str, content: list | str, schema: Type[T], effort: str = "low") -> T | None:
    """Structured extraction. Returns None on any failure so callers fall back."""
    client = _get_client()
    if client is None or _disabled_reason:
        return None
    import anthropic
    try:
        resp = client.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=system,
            output_config={"effort": effort},
            messages=[{"role": "user", "content": content}],
            output_format=schema,
        )
        if not _call_ok(resp):
            return None
        return resp.parsed_output
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        _disable(f"auth: {e}")
    except TypeError as e:  # no credentials resolvable at request time
        _disable(f"no credentials: {e}")
    except anthropic.APIConnectionError as e:
        _disable(f"network: {e}")
    except anthropic.APIStatusError as e:
        log.warning("Claude API error %s: %s", e.status_code, e)
    except Exception as e:  # noqa: BLE001 - schema validation etc.
        log.warning("Claude parse failed: %s", e)
    return None


def text(system: str, prompt: str, effort: str = "low") -> str | None:
    client = _get_client()
    if client is None or _disabled_reason:
        return None
    import anthropic
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=system,
            output_config={"effort": effort},
            messages=[{"role": "user", "content": prompt}],
        )
        if not _call_ok(resp):
            return None
        return "".join(b.text for b in resp.content if b.type == "text").strip() or None
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as e:
        _disable(f"auth: {e}")
    except TypeError as e:
        _disable(f"no credentials: {e}")
    except anthropic.APIConnectionError as e:
        _disable(f"network: {e}")
    except anthropic.APIStatusError as e:
        log.warning("Claude API error %s: %s", e.status_code, e)
    return None


def file_block(filename: str, data: bytes) -> dict | None:
    """Turn an uploaded image/PDF into a Claude content block."""
    ext = filename.lower().rsplit(".", 1)[-1]
    b64 = base64.standard_b64encode(data).decode()
    if ext == "pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}}
    media = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}.get(ext)
    if media:
        return {"type": "image", "source": {"type": "base64", "media_type": media, "data": b64}}
    return None
