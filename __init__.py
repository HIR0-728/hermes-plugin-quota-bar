"""quota-bar: weekly Claude / ChatGPT-Codex usage.

- Desktop: status-bar chip (desktop/plugin.js) backed by dashboard/plugin_api.py.
- Desktop, per profile: the ``plugin.quota-bar.read`` RPC registered here, so the chip can follow the focused chat.
- CLI / TUI / messaging: the ``/quota`` slash command registered here (same data and cache logic).
Read-only; no agent tools or hooks.
"""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path

_API_PATH = Path(__file__).resolve().parent / "dashboard" / "plugin_api.py"
_API_MODULE = "quota_bar_plugin_api"
SHORT = {"anthropic": "Claude", "openai-codex": "GPT"}
WARN_AT = 85


def _api():
    """dashboard/plugin_api.py, loaded once by path (the package dir name has a hyphen)."""
    module = sys.modules.get(_API_MODULE)
    if module is None:
        spec = importlib.util.spec_from_file_location(_API_MODULE, _API_PATH)
        if spec is None or spec.loader is None:
            raise ImportError(f"cannot load {_API_PATH}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        sys.modules[_API_MODULE] = module
    return module


def _weekly(provider: dict) -> dict | None:
    """Account-wide weekly window first (same rule as the desktop chip)."""
    weeks = [w for w in provider.get("windows") or [] if w.get("kind") == "week"]
    return next((w for w in weeks if w.get("scope") == "account"), weeks[0] if weeks else None)


def _reset_label(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%m/%d %H:%M")
    except ValueError:
        return iso


def format_quota(body: dict) -> str:
    used_parts, reset_parts, notes = [], [], []
    for p in body.get("providers") or []:
        name = SHORT.get(p.get("id"), p.get("name") or "?")
        week = _weekly(p)
        used = week.get("used") if week else None
        if week is None or used is None:
            used_parts.append(f"{name} —")
            if p.get("error"):
                notes.append(f"{name}: {p['error']}")
            continue
        pct = round(used)
        used_parts.append(f"{name} {pct}%{'!' if pct >= WARN_AT else ''}")
        reset_parts.append(f"{name} {_reset_label(week.get('reset'))}")
    lines = [f"週間使用量（{body.get('profile') or 'default'}）: " + " · ".join(used_parts)]
    if reset_parts:
        lines.append("リセット: " + " · ".join(reset_parts))
    lines += notes
    return "\n".join(lines)


def _handle_quota(raw_args: str = "") -> str:
    arg = (raw_args or "").strip().lower()
    if arg not in ("", "refresh"):
        return "Usage: /quota [refresh]"
    return format_quota(_api().snapshot(refresh=arg == "refresh"))


def register(ctx):
    ctx.register_command(
        "quota",
        handler=_handle_quota,
        description="Claude と ChatGPT/Codex の週間使用量を表示",
        args_hint="[refresh]",
    )
    # Older Hermes has no plugin RPC; the desktop chip then falls back to the REST route.
    register_rpc = getattr(ctx, "register_rpc", None)
    if register_rpc is not None:
        register_rpc("read", _api().rpc_read)
