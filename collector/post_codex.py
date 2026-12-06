"""Extract Codex rate-limit events from local rollout logs and POST them to Apps Script.

Only ``token_count`` event fields are kept in memory. Login credentials and conversation
text are neither read nor transmitted.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

CLAUDE_USAGE_URL = "https://api.anthropic.com/api/oauth/usage"
CLAUDE_POLL_SECONDS = 600  # The OAuth usage endpoint is undocumented and rate-limits frequent polling.

EXPECTED_WINDOWS = ("5h", "7d")
GAS_URL = os.environ["GAS_WEBAPP_URL"]
INGEST_TOKEN = os.environ["GAS_INGEST_TOKEN"]


def codex_homes() -> list[Path]:
    homes = [Path.home() / ".codex"]
    for raw in os.environ.get("CODEX_EXTRA_HOMES", "").split(os.pathsep):
        if raw.strip():
            homes.append(Path(raw.strip()).expanduser())
    unique: dict[str, Path] = {}
    for home in homes:
        unique[str(home.resolve(strict=False)).casefold()] = home
    return list(unique.values())


def rollout_files() -> list[tuple[float, Path]]:
    files: list[tuple[float, Path]] = []
    for home in codex_homes():
        for section in ("sessions", "archived_sessions"):
            root = home / section
            try:
                for path in root.rglob("rollout-*.jsonl"):
                    try:
                        files.append((path.stat().st_mtime, path))
                    except OSError:
                        continue
            except OSError:
                continue
    return sorted(files, key=lambda item: item[0], reverse=True)


def parse_time(value: object) -> float | None:
    if isinstance(value, (int, float)):
        value = float(value)
        return value * 1000 if value < 100_000_000_000 else value
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp() * 1000
    except ValueError:
        return None


def read_token_events(path: Path, mtime: float) -> list[dict]:
    events = []
    try:
        with path.open("r", encoding="utf-8", errors="replace") as stream:
            for line_number, line in enumerate(stream):
                try:
                    event = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                payload = event.get("payload", event) if isinstance(event, dict) else {}
                if not isinstance(payload, dict) or payload.get("type") != "token_count":
                    continue
                observed = None
                for obj in (event, payload):
                    if isinstance(obj, dict):
                        for key in ("timestamp", "created_at", "updated_at"):
                            observed = parse_time(obj.get(key))
                            if observed is not None:
                                break
                    if observed is not None:
                        break
                events.append({
                    "payload": payload,
                    "observed_at": observed if observed is not None else mtime * 1000,
                    "file_mtime": mtime * 1000,
                    "line": line_number,
                })
    except OSError:
        return events
    return events


def window_name(key: str, value: dict) -> str:
    minutes = value.get("window_minutes")
    if minutes is None and value.get("window_seconds") is not None:
        minutes = float(value["window_seconds"]) / 60
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        minutes = None
    if minutes == 300:
        return "5h"
    if minutes == 10080:
        return "7d"
    if key == "primary":
        return "5h"
    if key == "secondary":
        return "7d"
    return key


def reset_ms(value: object) -> float | None:
    parsed = parse_time(value)
    if parsed is not None:
        return parsed
    try:
        seconds = float(value)
        return seconds * 1000 if seconds > 0 else None
    except (TypeError, ValueError):
        return None


def select_usage(events: list[dict], now_ms: float) -> dict:
    events.sort(key=lambda event: (event["observed_at"], event["file_mtime"], event["line"]), reverse=True)
    live: dict[str, dict] = {}
    stale: dict[str, dict] = {}
    live_at: dict[str, float] = {}
    total_tokens = None
    tokens_at = float("inf")

    for event in events:
        payload = event["payload"]
        info = payload.get("info") or {}
        usage = info.get("total_token_usage") or {}
        if total_tokens is None and usage.get("total_tokens") is not None:
            total_tokens = usage["total_tokens"]
            tokens_at = event["observed_at"]
        limits = payload.get("rate_limits") or {}
        if not isinstance(limits, dict):
            continue
        for key, raw in limits.items():
            if not isinstance(raw, dict):
                continue
            try:
                pct = float(raw["used_percent"])
            except (KeyError, TypeError, ValueError):
                continue
            name = window_name(str(key), raw)
            reset = reset_ms(raw.get("resets_at"))
            window = {"name": name, "pct": pct}
            if reset is not None:
                window["resets_at"] = datetime.fromtimestamp(reset / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
            if reset is not None and reset > now_ms:
                if name not in live:
                    live[name] = window
                    live_at[name] = event["observed_at"]
            elif name not in stale:
                stale[name] = window
        if total_tokens is not None and all(name in live for name in EXPECTED_WINDOWS):
            break

    windows = live or stale
    ordered = [windows[name] for name in EXPECTED_WINDOWS if name in windows]
    ordered.extend(value for name, value in windows.items() if name not in EXPECTED_WINDOWS)
    codex = {"tool": "codex", "label": "OpenAI Codex", "windows": ordered, "confidence": "live"}
    if total_tokens is not None:
        codex["tokens"] = {"total": total_tokens}
    if not live and stale:
        codex["confidence"] = "stale"
        reset_values = [reset_ms(value.get("resets_at")) or 0 for value in stale.values()]
        latest_reset = max(reset_values, default=0)
        codex["staleSince"] = datetime.fromtimestamp(latest_reset / 1000, timezone.utc).isoformat().replace("+00:00", "Z") if latest_reset else None
        codex["noteKey"] = "codexStale"
    elif not live:
        codex["confidence"] = "partial"
    return {
        "codex": codex,
        "complete": total_tokens is not None and all(name in live for name in EXPECTED_WINDOWS),
        "min_winner_at": min([tokens_at, *live_at.values()]) if live and total_tokens is not None else float("inf"),
    }


def collect_codex_usage() -> dict | None:
    files = rollout_files()
    if not files:
        return None
    events: list[dict] = []
    now_ms = datetime.now(timezone.utc).timestamp() * 1000
    selection = None
    for index, (mtime, path) in enumerate(files):
        events.extend(read_token_events(path, mtime))
        selection = select_usage(events, now_ms)
        next_mtime = files[index + 1][0] * 1000 if index + 1 < len(files) else float("-inf")
        if selection["complete"] and next_mtime < selection["min_winner_at"]:
            break
    if selection is None or (not selection["codex"].get("windows") and "tokens" not in selection["codex"]):
        return None
    return selection["codex"]


def app_server_command() -> list[str] | None:
    """Resolve the installed Codex executable without reading its credentials."""
    configured = os.environ.get("CODEX_EXE")
    candidates = [configured] if configured else []
    found = shutil.which("codex.exe") or shutil.which("codex")
    if found:
        candidates.append(found)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.extend(str(p) for p in Path(local).glob("OpenAI/Codex/bin/*/codex.exe"))
        candidates.extend(str(p) for p in Path(local).glob("Programs/OpenAI/Codex/bin/codex.exe"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return [candidate, "app-server"]
    return None


def collect_live_usage(timeout: float = 12.0) -> dict | None:
    """Ask Codex app-server for its current account limits (auth stays in Codex)."""
    command = app_server_command()
    if not command:
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                            errors="replace", bufsize=1, creationflags=flags)
    messages: queue.Queue[str | None] = queue.Queue()

    def read_stdout() -> None:
        try:
            for line in proc.stdout:
                messages.put(line)
        finally:
            messages.put(None)

    threading.Thread(target=read_stdout, daemon=True).start()

    def send(message: dict) -> None:
        proc.stdin.write(json.dumps(message, separators=(",", ":")) + "\n")
        proc.stdin.flush()

    def response(request_id: int, deadline: float) -> dict:
        import time
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("Codex app-server timed out")
            try:
                line = messages.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError("Codex app-server timed out") from exc
            if line is None:
                raise RuntimeError("Codex app-server exited before replying")
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if msg.get("id") == request_id:
                if msg.get("error"):
                    raise RuntimeError("Codex app-server rejected usage request")
                return msg

    import time
    deadline = time.monotonic() + timeout
    try:
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "codex-kindle-dashboard", "version": "1.0"}}})
        response(1, deadline)
        send({"method": "initialized", "params": {}})
        send({"id": 2, "method": "account/rateLimits/read", "params": {}})
        result = response(2, deadline).get("result", {}).get("rateLimits", {})
        windows = []
        for slot, raw in result.items():
            if not isinstance(raw, dict):
                continue
            duration = raw.get("windowDurationMins")
            name = {300: "5h", 10080: "7d"}.get(duration)
            pct = raw.get("usedPercent")
            if name and isinstance(pct, (int, float)):
                window = {"name": name, "pct": float(pct)}
                reset = raw.get("resetsAt")
                if isinstance(reset, (int, float)) and reset > 0:
                    window["resets_at"] = datetime.fromtimestamp(reset, timezone.utc).isoformat().replace("+00:00", "Z")
                windows.append(window)
        order = {"5h": 0, "7d": 1}
        windows.sort(key=lambda w: order[w["name"]])
        codex = {"tool": "codex", "label": "OpenAI Codex", "windows": windows,
                 "confidence": "live", "source": "app-server"}
        # Codex app-server includes the signed-in account's credit balance in
        # the same rate-limits response. Preserve it so the Kindle can display
        # the actual account balance instead of a sample or placeholder.
        credits = result.get("credits") if isinstance(result, dict) else None
        if isinstance(credits, dict) and ("balance" in credits or credits.get("unlimited")):
            codex["credits"] = credits
        return codex if windows else None
    finally:
        try:
            proc.stdin.close()
        except (OSError, AttributeError):
            pass
        if proc.poll() is None:
            proc.terminate()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            proc.kill()


def post_usage(codex: dict) -> None:
    post_updates({"codex": codex})


def claude_cache_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "CodexKindle"
    base.mkdir(parents=True, exist_ok=True)
    return base / "claude-usage-cache.json"


def load_claude_cache() -> dict:
    try:
        cached = json.loads(claude_cache_path().read_text(encoding="utf-8"))
        return cached if isinstance(cached, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_claude_cache(cache: dict) -> None:
    path = claude_cache_path()
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, separators=(",", ":")), encoding="utf-8")
    os.replace(temporary, path)


def collect_claude_usage() -> dict | None:
    """Read the Claude Code OAuth usage snapshot without logging or transmitting tokens."""
    cache = load_claude_cache()
    now = datetime.now(timezone.utc).timestamp()
    credentials_path = Path(os.environ.get("CLAUDE_CREDENTIALS_FILE", str(Path.home() / ".claude" / ".credentials.json")))
    try:
        credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
        oauth = credentials.get("claudeAiOauth", {})
        access_token = oauth.get("accessToken")
        expires_at = float(oauth.get("expiresAt", 0)) / 1000
    except (OSError, json.JSONDecodeError, AttributeError, TypeError, ValueError):
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None
    if not isinstance(access_token, str) or not access_token or (expires_at and expires_at <= now):
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None

    last_poll = float(cache.get("last_poll", 0) or 0)
    retry_after = float(cache.get("retry_after_until", 0) or 0)
    if now < max(last_poll + CLAUDE_POLL_SECONDS, retry_after):
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None

    request = urllib.request.Request(CLAUDE_USAGE_URL, headers={
        "Authorization": "Bearer " + access_token,
        "anthropic-beta": "oauth-2025-04-20",
        "User-Agent": "Claude-Code/2.1.316",
        "Accept": "application/json",
    })
    cache["last_poll"] = now
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Honor the endpoint's backoff instruction, especially for HTTP 429.
        try:
            wait = max(60, int(exc.headers.get("Retry-After", "600")))
        except (TypeError, ValueError):
            wait = 600
        cache["retry_after_until"] = now + wait
        save_claude_cache(cache)
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None
    except (OSError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        save_claude_cache(cache)
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None

    windows = []
    for key, name in (("five_hour", "5h"), ("seven_day", "7d")):
        raw = payload.get(key) if isinstance(payload, dict) else None
        if not isinstance(raw, dict) or not isinstance(raw.get("utilization"), (int, float)):
            continue
        window = {"name": name, "pct": max(0, min(100, float(raw["utilization"]))) }
        if raw.get("resets_at"):
            window["resets_at"] = raw["resets_at"]
        windows.append(window)
    if not windows:
        save_claude_cache(cache)
        return cache.get("usage") if isinstance(cache.get("usage"), dict) else None
    usage = {"tool": "claude", "label": "Claude", "windows": windows, "confidence": "live", "source": "oauth-usage"}
    extra = payload.get("extra_usage") if isinstance(payload, dict) else None
    if isinstance(extra, dict):
        clean_extra = {}
        for key in ("is_enabled", "used_credits", "monthly_limit", "utilization", "currency"):
            value = extra.get(key)
            if isinstance(value, (bool, int, float, str)) or value is None:
                clean_extra[key] = value
        usage["extra_usage"] = clean_extra
    else:
        cached_extra = cache.get("usage", {}).get("extra_usage") if isinstance(cache.get("usage"), dict) else None
        if isinstance(cached_extra, dict):
            usage["extra_usage"] = cached_extra
    cache["usage"] = usage
    cache["retry_after_until"] = 0
    save_claude_cache(cache)
    return usage


def post_updates(updates: dict) -> None:
    body = json.dumps(updates, separators=(",", ":")).encode("utf-8")
    url = GAS_URL + "?" + urllib.parse.urlencode({"token": INGEST_TOKEN})
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Apps Script rejected the usage update")
    print("Usage snapshots posted:", ", ".join(sorted(updates)))
    codex = updates.get("codex", {})
    credits = codex.get("credits", {}) if isinstance(codex, dict) else {}
    if isinstance(credits, dict) and credits.get("balance") is not None:
        try:
            print(f"Codex account credit balance synchronized: {int(float(credits['balance']) + 0.5)} credit")
        except (TypeError, ValueError, OverflowError):
            pass


def main() -> None:
    updates = {}
    try:
        claude = collect_claude_usage()
        if claude:
            updates["claude"] = claude
    except (OSError, RuntimeError, TimeoutError, ValueError, urllib.error.URLError) as exc:
        print("Claude usage read unavailable (" + type(exc).__name__ + ")", file=sys.stderr)
    try:
        codex = collect_live_usage()
    except (OSError, RuntimeError, TimeoutError, ValueError) as exc:
        # Keep exception strings out of logs because URL-related errors can
        # contain the Apps Script token query parameter.
        print("Live Codex usage read unavailable; trying local rollout snapshot (" +
              type(exc).__name__ + ")", file=sys.stderr)
        codex = None
    codex = codex or collect_codex_usage()
    if codex is not None:
        updates["codex"] = codex
    if not updates:
        print("No new Claude or Codex usage snapshot; retaining the last bridge values")
        return
    post_updates(updates)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, urllib.error.URLError, RuntimeError) as exc:
        print("Codex collector error (" + type(exc).__name__ + ")", file=sys.stderr)
        sys.exit(1)
