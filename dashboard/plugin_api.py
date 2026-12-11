"""Read-only subscription quota for the quota-bar desktop chip and the /quota command.

GET /api/plugins/quota-bar/quota[?refresh=true]; ``snapshot()`` is the same body for in-process callers.
Only labels, percentages and reset times leave this module — never tokens,
emails or the raw provider payload.
"""
from __future__ import annotations

import asyncio
import contextvars
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi import APIRouter

from agent.account_usage import fetch_account_usage

router = APIRouter()

PROVIDERS = (("anthropic", "Claude"), ("openai-codex", "ChatGPT / Codex"))
# Claude plan limits come from the profile's own Claude Code login (its `claude_config_dir`) when this
# provider is installed; core's `anthropic` provider only knows Hermes' own Anthropic credential.
DIRECTSDK = "claude-subscription-directsdk-experimental"
CACHE_TTL_S = 120.0
_WINDOW_NAMES = {18000: "5h", 604800: "Weekly"}

# One gateway serves every profile from one process, so the cache is kept per profile name: a shared slot
# would show one profile's quota under another's name. Each profile has its own lock so a slow fetch for
# one never stalls the others.
_cache: dict[str, dict] = {}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(profile: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(profile, threading.Lock())


def _iso(value) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        value = datetime.fromtimestamp(float(value), tz=timezone.utc)
    return value.isoformat() if isinstance(value, datetime) else str(value)


def _kind(label: str) -> str:
    return "week" if "week" in label.lower() else "session"


def _window(label, used, reset, scope) -> dict:
    return {"label": label, "used": None if used is None else float(used),
            "reset": _iso(reset), "kind": _kind(label), "scope": scope}


def _extra_codex_windows(raw: dict | None) -> list[dict]:
    """Model-specific Codex limits (e.g. Spark) live outside the main rate_limit."""
    out = []
    for item in (raw or {}).get("additional_rate_limits") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("limit_name") or item.get("metered_feature") or "Extra")
        rate = item.get("rate_limit") or {}
        for key in ("primary_window", "secondary_window"):
            win = rate.get(key)
            if not isinstance(win, dict) or win.get("used_percent") is None:
                continue
            span = _WINDOW_NAMES.get(win.get("limit_window_seconds"), key.split("_")[0])
            out.append(_window(f"{name} · {span}", win["used_percent"], win.get("reset_at"), "model"))
    return out


def _profile_name() -> str:
    from hermes_constants import get_hermes_home
    home = get_hermes_home()
    return home.name if home.parent.name == "profiles" else "default"


def _directsdk_installed() -> bool:
    try:
        from providers import get_provider_profile
        return get_provider_profile(DIRECTSDK) is not None
    except Exception:
        return False


def _fetch(provider: str):
    """Usage of the account THIS profile runs on, never another profile's or the OS user's login."""
    if provider == "anthropic" and _directsdk_installed():
        # No fallback to core's `anthropic` here: that would show a different account than the one in use.
        return fetch_account_usage(DIRECTSDK, read_only=True)
    if provider == "openai-codex":
        # Same resolver the agent uses for inference, so a profile-own (credential pool) login wins over the
        # shared default-profile one. Failures propagate: no guessing which account to show.
        from hermes_cli.runtime_provider import resolve_runtime_provider
        creds = resolve_runtime_provider(requested="openai-codex")
        key = str(creds.get("api_key") or "").strip()
        if key:
            return fetch_account_usage(provider, api_key=key, base_url=creds.get("base_url"), read_only=True)
    return fetch_account_usage(provider, read_only=True)


def _read(provider: str, name: str) -> dict:
    entry = {"id": provider, "name": name, "plan": None, "error": None, "windows": []}
    try:
        snap = _fetch(provider)
    except Exception as exc:  # fail open: one provider must not hide the other
        entry["error"] = str(exc) or type(exc).__name__
        return entry
    if snap is None:
        entry["error"] = "not signed in"
        return entry
    entry["plan"] = snap.plan
    entry["error"] = snap.unavailable_reason
    entry["windows"] = [_window(w.label, w.used_percent, w.reset_at, w.scope) for w in snap.windows]
    if provider == "openai-codex":
        entry["windows"] += _extra_codex_windows(snap.raw)
    return entry


@router.get("/quota")
async def quota(refresh: bool = False):
    return await asyncio.to_thread(snapshot, refresh)


def snapshot(refresh: bool = False) -> dict:
    """Cached usage body shared by the REST route, the RPC and the /quota slash command."""
    profile = _profile_name()
    with _lock_for(profile):
        entry = _cache.get(profile)
        if refresh or entry is None or time.monotonic() - entry["at"] > CACHE_TTL_S:
            # Profile secrets live in ContextVars, which a bare pool thread does not inherit (that made every
            # read fail with "profile-scoping bug"). Copy the context here, in the caller's thread — one copy
            # per task, since a Context cannot be entered by two threads at once.
            runs = [contextvars.copy_context().run for _ in PROVIDERS]
            with ThreadPoolExecutor(max_workers=len(PROVIDERS)) as pool:
                providers = list(pool.map(lambda run, pn: run(_read, *pn), runs, PROVIDERS))
            entry = _cache[profile] = {
                "at": time.monotonic(),
                "body": {"profile": profile, "providers": providers,
                         "fetched_at": datetime.now(timezone.utc).isoformat()},
            }
        return entry["body"]


def rpc_read(params: dict, *, session_id: str | None = None) -> dict:
    """``plugin.quota-bar.read``: the same body, answered by the gateway of the profile the desktop asks.

    The REST route always lands on the app's ambient profile; this one is routed per call
    (``host.requestProfile``), which is how the chip follows the chat — or Bot — being looked at.
    """
    return snapshot(bool((params or {}).get("refresh")))
