"""Subscription agents as model backends: Claude Code (`claude -p`), Codex (`codex exec`) and Google Antigravity
(`agy` headless stream-json).

These are the vendors' own CLIs, used through their documented non-interactive modes, signed in with the user's
own subscription (claude.ai / ChatGPT / Google login). AXIOM never reads or copies their credentials and never calls private
endpoints. Subscription plans have usage limits, so AXIOM meters every call and enforces a daily cap
(`AXIOM_SUBSCRIPTION_DAILY_LIMIT`); bulk work (transcription, optimization) stays on the local model by default.

All three CLIs are *tool-using agents*, and the prompts contain text from an untrusted PDF. Every call therefore runs
  * with all tools disabled (Claude Code: `--tools ""`; Codex: shell/exec/browser/computer/apps/plugins/hooks
    features off, web search disabled, read-only sandbox; Antigravity: a private text-only agent with an empty
    tool allowlist, strict permissions with deny rules, and the terminal sandbox),
  * in a fresh, empty temporary working directory that is deleted afterwards,
  * without the user's MCP servers, settings, hooks, skills or project instructions,
  * without session persistence,
  * with a minimal environment (API keys removed, so the CLI uses the subscription login, never API billing).
The model can only return text; that text is then parsed and validated like any other model output.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from axiom.model_adapters.base import AdapterUnavailable, ChatRequest, ChatResult

_ENV_KEEP = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "XDG_CONFIG_HOME",
             "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "CODEX_HOME",
             "CLAUDE_CONFIG_DIR", "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
             "https_proxy", "http_proxy", "no_proxy")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in _ENV_KEEP}
    env["NO_COLOR"] = "1"
    return env


def _run(args: list[str], stdin: str, cwd: str, timeout: float, env: dict | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, input=stdin, capture_output=True, text=True, cwd=cwd,
                              env=_env() if env is None else env,
                              timeout=timeout, start_new_session=True)
    except FileNotFoundError as e:
        raise AdapterUnavailable(f"{args[0]} is not installed") from e
    except subprocess.TimeoutExpired as e:
        raise AdapterUnavailable(f"{args[0]} timed out after {timeout:.0f}s") from e


def _strip_for_openai(schema):
    """OpenAI structured outputs reject some JSON-Schema keywords; our own validator still checks them."""
    if isinstance(schema, dict):
        return {k: _strip_for_openai(v) for k, v in schema.items()
                if k not in ("minItems", "maxItems", "minimum", "maximum", "minLength", "maxLength")}
    if isinstance(schema, list):
        return [_strip_for_openai(x) for x in schema]
    return schema


class ClaudeCodeAdapter:
    """`claude -p` with a model alias (sonnet, opus, haiku, fable) or a full model name. Images (scan crops) are
    sent inline in a stream-json user message, so no file access or tool is needed."""

    model_class = "premium"
    supports_vision = True
    kind = "subscription"

    def __init__(self, model: str = "sonnet", binary: str = "claude", timeout: float = 900):
        self.model = model
        self.binary = binary
        self.timeout = timeout
        self.name = f"claude-code:{model}"

    def installed(self) -> bool:
        return shutil.which(self.binary) is not None

    def login_status(self) -> dict:
        if not self.installed():
            return {"installed": False, "logged_in": False, "detail": "claude CLI not found"}
        try:
            r = subprocess.run([self.binary, "auth", "status"], capture_output=True, text=True, timeout=20, env=_env())
            d = json.loads(r.stdout or "{}")
            # only the non-identifying fields leave this function
            return {"installed": True, "logged_in": bool(d.get("loggedIn")),
                    "detail": f"signed in via {d.get('authMethod', '?')}" if d.get("loggedIn") else "not signed in — run `claude` once"}
        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
            return {"installed": True, "logged_in": False, "detail": "could not read login status"}

    def chat(self, req: ChatRequest) -> ChatResult:
        stream = bool(req.images)
        args = [self.binary, "-p", "--output-format", "stream-json" if stream else "json", "--tools", "", "--strict-mcp-config",
                "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
                "--model", self.model, "--effort", "high" if req.thinking else "low",
                "--system-prompt", req.system or "You are a careful physics tutor."]
        if req.json_schema is not None:
            args += ["--json-schema", json.dumps(req.json_schema)]
        stdin = req.user_text
        if stream:
            args += ["--input-format", "stream-json", "--verbose"]
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.b64encode(i.png).decode()}} for i in req.images]
            content.append({"type": "text", "text": req.user_text})
            stdin = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="axiom-claude-") as cwd:
            r = _run(args, stdin, cwd, self.timeout)
        try:
            if stream:  # one JSON event per line; the last "result" event carries the answer
                d = next(json.loads(line) for line in reversed(r.stdout.splitlines())
                         if line.startswith("{") and '"type":"result"' in line.replace(" ", ""))
            else:
                d = json.loads(r.stdout)
        except (json.JSONDecodeError, StopIteration) as e:
            raise AdapterUnavailable(f"{self.name}: unexpected output ({(r.stderr or r.stdout)[-300:]})") from e
        if d.get("is_error") or d.get("subtype") != "success":
            raise AdapterUnavailable(f"{self.name}: {str(d.get('result') or d.get('subtype'))[:300]}")
        text = json.dumps(d["structured_output"]) if d.get("structured_output") is not None else d.get("result", "")
        u = d.get("usage") or {}
        prompt = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        return ChatResult(text, self.name, prompt or None, u.get("output_tokens"), time.monotonic() - t0, "stop")


class CodexAdapter:
    """`codex exec`, signed in with ChatGPT. `model=None` uses the CLI's default model."""

    model_class = "premium"
    supports_vision = False
    kind = "subscription"
    _DISABLE = ("shell_tool", "unified_exec", "apps", "plugins", "hooks", "browser_use", "browser_use_external",
                "in_app_browser", "computer_use", "tool_suggest", "skill_mcp_dependency_install")

    def __init__(self, model: str | None = None, binary: str = "codex", timeout: float = 900):
        self.model = model
        self.binary = binary
        self.timeout = timeout
        self.name = f"codex:{model or 'default'}"

    def installed(self) -> bool:
        return shutil.which(self.binary) is not None

    def login_status(self) -> dict:
        if not self.installed():
            return {"installed": False, "logged_in": False, "detail": "codex CLI not found"}
        try:
            r = subprocess.run([self.binary, "login", "status"], capture_output=True, text=True, timeout=20, env=_env())
            out = (r.stdout + r.stderr).strip()
            ok = r.returncode == 0 and "logged in" in out.lower() and "not" not in out.lower().split("logged in")[0]
            return {"installed": True, "logged_in": ok, "detail": out.splitlines()[0][:80] if out else ""}
        except (subprocess.TimeoutExpired, OSError):
            return {"installed": True, "logged_in": False, "detail": "could not read login status"}

    def chat(self, req: ChatRequest) -> ChatResult:
        if req.images:
            raise AdapterUnavailable(f"{self.name} cannot read images here; transcription stays on the local model")
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="axiom-codex-") as cwd:
            out = Path(cwd) / ".last.txt"
            args = [self.binary, "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral",
                    "--skip-git-repo-check", "--sandbox", "read-only", "-C", cwd, "--color", "never",
                    "-c", "web_search=disabled",
                    "-c", f'model_reasoning_effort="{"high" if req.thinking else "low"}"', "-o", str(out)]
            for f in self._DISABLE:
                args += ["--disable", f]
            if self.model:
                args += ["-m", self.model]
            if req.json_schema is not None:
                sp = Path(cwd) / ".schema.json"
                sp.write_text(json.dumps(_strip_for_openai(req.json_schema)))
                args += ["--output-schema", str(sp)]
            prompt = (("Instructions:\n" + req.system + "\n\n") if req.system else "") + req.user_text
            r = _run(args + ["-"], prompt, cwd, self.timeout)
            text = out.read_text() if out.exists() else ""
        if r.returncode != 0 or not text.strip():
            tail = "\n".join((r.stderr or r.stdout or "").strip().splitlines()[-4:])
            raise AdapterUnavailable(f"{self.name}: {tail[:300] or 'no output'}")
        return ChatResult(text.strip(), self.name, None, None, time.monotonic() - t0, "stop")


def _agy_env(home: Path) -> dict:
    env = _env()
    # Linux agy keeps its login in the OS credential store (fallback under XDG_CONFIG_HOME).
    # Its settings, plugins, hooks, MCP configuration and transcripts live under HOME/.gemini.
    env.setdefault("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    env["HOME"] = str(home)
    for key in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME", "CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        env.pop(key, None)
    return env


@lru_cache(maxsize=8)
def _agy_model_list(binary: str, _minute: int) -> tuple[tuple[tuple[str, str], ...], str]:
    if not shutil.which(binary):
        return (), "agy CLI not found"
    try:
        with tempfile.TemporaryDirectory(prefix="axiom-agy-models-") as cwd:
            r = subprocess.run([binary, "models"], capture_output=True, text=True, timeout=12, env=_agy_env(Path(cwd)),
                               cwd=cwd, stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return (), "could not list Antigravity models"
    entries = {}
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            slug, sep, label = line.partition("\t")
            if sep and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", slug) and label.strip() and slug != "default":
                entries[slug] = label.strip()
    if entries:
        return tuple(entries.items()), "signed in"
    if re.search(r"sign[ -]?in|authenticat|not logged in", r.stdout + r.stderr, re.I):
        return (), "not signed in — run `agy` once"
    return (), "could not list Antigravity models — try `agy models`"


class AntigravityAdapter:
    """Use a discovered model slug verbatim, including its reasoning-effort suffix."""

    model_class = "premium"
    supports_vision = False
    kind = "subscription"
    decoding = "agy-text-json-v1"
    _DENY = ("read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)", "command(*)", "unsandboxed(*)",
             "mcp(*)")
    SETTINGS = {"toolPermission": "strict", "permissions": {"allow": [], "ask": [], "deny": list(_DENY)},
                "enableTerminalSandbox": True, "allowNonWorkspaceAccess": False, "disableSlashCommands": True,
                "artifactReviewPolicy": "asks-for-review", "trustedWorkspaces": [], "modelProvider": "",
                "historySize": 0, "agentMode": "", "useG1Credits": False}
    AGENT = ("---\nname: axiom-text\ndescription: Text-only study assistant\n"
             "tools: []\nsubagent: false\n---\nAnswer from the provided text without tools.\n")

    def __init__(self, model: str | None = None, binary: str = "agy", timeout: float = 900):
        self.model = model
        self.binary = binary
        self.timeout = timeout
        self.name = f"antigravity:{model or 'default'}"

    def installed(self) -> bool:
        return shutil.which(self.binary) is not None

    def model_list(self) -> dict[str, str]:
        return dict(_agy_model_list(self.binary, int(time.monotonic() // 60))[0])

    def login_status(self) -> dict:
        entries, detail = _agy_model_list(self.binary, int(time.monotonic() // 60))
        return {"installed": self.installed(), "logged_in": bool(entries), "detail": detail}

    def chat(self, req: ChatRequest) -> ChatResult:
        if req.images:
            raise AdapterUnavailable(f"{self.name} cannot read images here; transcription stays on the local model")
        t0 = time.monotonic()
        with tempfile.TemporaryDirectory(prefix="axiom-agy-") as tmp:
            home = Path(tmp) / "home"
            agent_dir = home / ".gemini/config/agents/axiom-text"
            agent_dir.mkdir(parents=True)
            (agent_dir / "agent.md").write_text(self.AGENT, encoding="utf-8")
            cwd = Path(tmp) / "workspace"
            cwd.mkdir()
            # Stream JSON keeps the document text out of argv. An effort flag would override the selected variant.
            args = [self.binary, "--input-format", "stream-json", "--output-format", "stream-json",
                    "--agent", "axiom-text", "--disable-slash-commands", "--sandbox", "--settings",
                    json.dumps(self.SETTINGS)]
            if self.model:
                args += ["--model", self.model]
            instructions = req.system or ""
            if req.json_schema is not None:
                # agy's structured-output mode depends on its finish tool. Keep the agent tool-free and
                # let AXIOM's normal JSON parsing and validation handle the returned text.
                instructions += "\nReturn exactly one JSON value matching this schema, with no prose or code fences:\n"
                instructions += json.dumps(req.json_schema, ensure_ascii=False)
            prompt = (("Instructions:\n" + instructions + "\n\n") if instructions else "") + req.user_text
            stdin = json.dumps({"event": "user", "message": {"content": [{"type": "text", "text": prompt}]}}) + "\n"
            r = _run(args, stdin, str(cwd), self.timeout, env=_agy_env(home))
        for line in reversed(r.stdout.splitlines()):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict) and event.get("event") == "result" and isinstance(event.get("result"), dict):
                d = event["result"]
                break
        else:
            raise AdapterUnavailable(f"{self.name}: {(r.stderr or 'no result from agy').strip()[:300]}")
        if r.returncode or d.get("status") != "SUCCESS":
            raise AdapterUnavailable(f"{self.name}: {str(d.get('error') or r.stderr.strip() or d.get('status'))[:300]}")
        text = json.dumps(d["structured_output"]) if d.get("structured_output") is not None else d.get("response", "")
        if not str(text).strip():
            raise AdapterUnavailable(f"{self.name}: empty response")
        u = d.get("usage") or {}
        out_tok = (u.get("output_tokens") or 0) + (u.get("thinking_tokens") or 0)
        return ChatResult(str(text).strip(), self.name, u.get("input_tokens"), out_tok or None,
                          time.monotonic() - t0, "stop")
