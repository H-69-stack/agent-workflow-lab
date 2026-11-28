"""LLM access for the lab.

The lab measures *workflow structure* and *evaluation fidelity*, so every number in this
repository is produced by deterministic code: the eight capabilities in :mod:`lab.kernel`
and the frozen classifier bank.  The model is used for exactly one thing — proposing
structural edits that a search policy could consider — and it is deliberately kept off the
scoring path.  If an LLM proposed the score too, the measurement and the thing being
measured would share an author, and the "fidelity ladder" result would mean nothing.

Three facts about the upstream endpoint were measured, not assumed, and each one shapes the
code below:

1. **It is a reasoning model and ``thinking={"type":"disabled"}`` is silently ignored.**
   Every response reports ``completion_tokens_details.reasoning_tokens`` (81-266 on short
   prompts) regardless of the flag.  So we never try to save money by disabling thinking,
   and the UI must not claim it is off.
2. **Reasoning tokens are drawn from the ``max_tokens`` budget.**  Measured: with
   ``max_tokens=30`` the response came back ``finish_reason="length"`` and an *empty*
   ``content``.  A small budget therefore does not yield a short answer, it yields no
   answer.  Hence :data:`MIN_COMPLETION_BUDGET`, which leaves room for reasoning *and* the
   JSON body.
3. **``response_format={"type":"json_object"}`` is honoured** (measured: a clean JSON body
   with no prose wrapper).  We still parse defensively, because a truncated response can
   come back empty and "the model returned nothing" must be a recorded outcome rather than
   a crash.

The API key is never hard-coded and never written into an artifact: it is read from the
environment, or from ``workflow-research-lab/.env`` (git-ignored, see ``.env.example``).
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .config import LAB_ROOT

#: The Tongji endpoint speaks the OpenAI Chat Completions dialect.
DEFAULT_BASE_URL = "https://agi.tongji.edu.cn/v1"
#: Case-sensitive: the endpoint echoes it back and rejects other spellings.
DEFAULT_MODEL = "DeepSeek-V4.1-Flash"

#: Reasoning tokens are billed against ``max_tokens`` and are invisible in ``content``.
#: Anything below this leaves the model unable to finish thinking *and* answer; measured
#: behaviour at 30 tokens is ``finish_reason="length"`` with empty content.
MIN_COMPLETION_BUDGET = 512

ENV_FILE = LAB_ROOT / ".env"

# Environment variable names.  ``WRL_`` prefixed so the lab can sit next to the main
# system without the two reading each other's ``LLM_*`` settings by accident.
ENV_BASE_URL = "WRL_LLM_BASE_URL"
ENV_MODEL = "WRL_LLM_MODEL"
ENV_API_KEY = "WRL_LLM_API_KEY"
ENV_TIMEOUT = "WRL_LLM_TIMEOUT_SECONDS"
ENV_MAX_TOKENS = "WRL_LLM_MAX_TOKENS"
ENV_RATE_IN = "WRL_LLM_RATE_IN_PER_1K"
ENV_RATE_OUT = "WRL_LLM_RATE_OUT_PER_1K"


# --------------------------------------------------------------------------- env file

def _read_env_file(path: Path) -> Dict[str, str]:
    """Minimal ``.env`` reader: ``KEY=VALUE``, ``#`` comments, optional quotes.

    Deliberately not python-dotenv: one dependency fewer, and the format we need is four
    lines.  Values already present in the process environment always win, so a test or a
    shell can override the file without editing it.
    """

    if not path.is_file():
        return {}
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            values[key] = value
    return values


_FILE_ENV = _read_env_file(ENV_FILE)


def _get(name: str, default: str = "") -> str:
    if name in os.environ and os.environ[name].strip():
        return os.environ[name].strip()
    return _FILE_ENV.get(name, default)


def _get_float(name: str, default: float) -> float:
    raw = _get(name)
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


# --------------------------------------------------------------------------- errors

class LLMError(RuntimeError):
    """A call that did not produce usable text.

    ``kind`` is machine-readable so the API layer can answer with a status code and the UI
    can say *why* instead of "something failed":

    ``not_configured``  no API key anywhere
    ``timeout``         the request exceeded the client timeout
    ``rate_limited``    429 from upstream
    ``http_error``      other non-2xx
    ``bad_payload``     200 but no usable choice/content
    """

    def __init__(self, kind: str, message: str, *, status: Optional[int] = None):
        super().__init__(message)
        self.kind = kind
        self.status = status


# --------------------------------------------------------------------------- results

@dataclass
class LLMResult:
    """One completion, with the token accounting the paper needs.

    ``reasoning_tokens`` is separate from ``completion_tokens`` upstream but *included* in
    it — we keep both so a cost table cannot silently under-count reasoning.
    """

    content: str
    model: str
    finish_reason: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    reasoning_tokens: int = 0
    latency_s: float = 0.0
    attempts: int = 1
    cost: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "content": self.content,
            "model": self.model,
            "finish_reason": self.finish_reason,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "reasoning_tokens": self.reasoning_tokens,
            "latency_s": round(self.latency_s, 3),
            "attempts": self.attempts,
            "cost": self.cost,
        }


@dataclass
class Ledger:
    """Running totals.  Mirror of what the paper tables need: calls, tokens, cost, failures.

    Not persisted: it describes *this process*.  Per-experiment attribution is stored in
    experiment events instead, because an experiment must be able to answer "how much did
    the model cost me" after a restart.
    """

    calls: int = 0
    failures: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    reasoning_tokens: int = 0
    cost: float = 0.0
    latency_s: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(self, result: LLMResult) -> None:
        with self._lock:
            self.calls += 1
            self.tokens_in += result.tokens_in
            self.tokens_out += result.tokens_out
            self.reasoning_tokens += result.reasoning_tokens
            self.cost += result.cost
            self.latency_s += result.latency_s

    def record_failure(self) -> None:
        with self._lock:
            self.calls += 1
            self.failures += 1

    def as_dict(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "calls": self.calls,
                "failures": self.failures,
                "tokens_in": self.tokens_in,
                "tokens_out": self.tokens_out,
                "reasoning_tokens": self.reasoning_tokens,
                "cost": round(self.cost, 6),
                "latency_s": round(self.latency_s, 3),
            }


# --------------------------------------------------------------------------- client

class LLMClient:
    """Thin OpenAI-compatible client with retries and a ledger.

    No SDK: the endpoint is one POST, and ``openai`` would add a dependency whose retry and
    error semantics we would then have to reason about on top of our own.
    """

    def __init__(
        self,
        *,
        base_url: str = "",
        api_key: str = "",
        model: str = "",
        timeout: float = 0.0,
        max_tokens: int = 0,
        rate_in_per_1k: float = 0.0,
        rate_out_per_1k: float = 0.0,
        max_attempts: int = 3,
    ):
        self.base_url = (base_url or _get(ENV_BASE_URL, DEFAULT_BASE_URL)).rstrip("/")
        self.api_key = api_key or _get(ENV_API_KEY)
        self.model = model or _get(ENV_MODEL, DEFAULT_MODEL)
        self.timeout = timeout or _get_float(ENV_TIMEOUT, 120.0)
        self.max_tokens = int(max_tokens or _get_float(ENV_MAX_TOKENS, 1200))
        self.rate_in_per_1k = rate_in_per_1k if rate_in_per_1k else _get_float(ENV_RATE_IN, 0.0)
        self.rate_out_per_1k = rate_out_per_1k if rate_out_per_1k else _get_float(ENV_RATE_OUT, 0.0)
        self.max_attempts = max(1, max_attempts)
        self.ledger = Ledger()

    # ---------------------------------------------------------------- introspection

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def describe(self) -> Dict[str, Any]:
        """What the UI shows on the status page.  Never includes the key itself."""
        key = self.api_key
        return {
            "configured": bool(key),
            "base_url": self.base_url,
            "model": self.model,
            "timeout_seconds": self.timeout,
            "max_tokens": self.max_tokens,
            "key_hint": (f"{key[:6]}…{key[-4:]}" if len(key) > 12 else ""),
            "key_source": "environment" if os.environ.get(ENV_API_KEY, "").strip() else (
                "file" if _FILE_ENV.get(ENV_API_KEY) else "none"
            ),
            "env_file": str(ENV_FILE),
            "env_file_exists": ENV_FILE.is_file(),
            "reasoning_model": True,
            "thinking_toggle_supported": False,
            "min_completion_budget": MIN_COMPLETION_BUDGET,
            "rates": {"in_per_1k": self.rate_in_per_1k, "out_per_1k": self.rate_out_per_1k},
            "ledger": self.ledger.as_dict(),
        }

    # ---------------------------------------------------------------- transport

    def _post(self, body: Dict[str, Any]) -> Tuple[Dict[str, Any], float]:
        import httpx  # local import: the module must stay importable without httpx around

        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
        return response, time.perf_counter() - started

    def complete(
        self,
        messages: List[Dict[str, str]],
        *,
        max_tokens: int = 0,
        temperature: Optional[float] = None,
        json_mode: bool = False,
    ) -> LLMResult:
        """One completion.  Retries transient failures with exponential backoff."""

        if not self.configured:
            raise LLMError(
                "not_configured",
                f"未配置 API key：请设置环境变量 {ENV_API_KEY}，或在 {ENV_FILE} 中填写（参考 .env.example）",
            )

        budget = max(int(max_tokens or self.max_tokens), MIN_COMPLETION_BUDGET)
        body: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": budget,
        }
        if temperature is not None:
            body["temperature"] = temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}

        last_error: Optional[LLMError] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response, elapsed = self._post(body)
            except Exception as exc:  # noqa: BLE001 - httpx raises a family of transport errors
                name = type(exc).__name__
                kind = "timeout" if "Timeout" in name else "http_error"
                last_error = LLMError(kind, f"{name}: {exc}")
                if attempt < self.max_attempts:
                    time.sleep(min(2.0 ** (attempt - 1), 8.0))
                    continue
                self.ledger.record_failure()
                raise last_error from exc

            if response.status_code == 429:
                last_error = LLMError("rate_limited", "上游限流 (429)", status=429)
                if attempt < self.max_attempts:
                    time.sleep(min(2.0 ** (attempt - 1), 8.0))
                    continue
                self.ledger.record_failure()
                raise last_error
            if response.status_code >= 400:
                detail = response.text[:400]
                last_error = LLMError(
                    "http_error", f"HTTP {response.status_code}: {detail}", status=response.status_code
                )
                if response.status_code >= 500 and attempt < self.max_attempts:
                    time.sleep(min(2.0 ** (attempt - 1), 8.0))
                    continue
                self.ledger.record_failure()
                raise last_error

            try:
                payload = response.json()
            except ValueError as exc:
                self.ledger.record_failure()
                raise LLMError("bad_payload", f"响应不是 JSON: {exc}") from exc

            choices = payload.get("choices") or []
            if not choices:
                self.ledger.record_failure()
                raise LLMError("bad_payload", "响应没有 choices")

            choice = choices[0] or {}
            message = choice.get("message") or {}
            content = message.get("content") or ""
            usage = payload.get("usage") or {}
            completion_details = usage.get("completion_tokens_details") or {}
            tokens_in = int(usage.get("prompt_tokens") or 0)
            tokens_out = int(usage.get("completion_tokens") or 0)
            reasoning = int(completion_details.get("reasoning_tokens") or 0)
            cost = (tokens_in / 1000.0) * self.rate_in_per_1k + (tokens_out / 1000.0) * self.rate_out_per_1k

            result = LLMResult(
                content=content,
                model=payload.get("model") or self.model,
                finish_reason=choice.get("finish_reason") or "",
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                reasoning_tokens=reasoning,
                latency_s=elapsed,
                attempts=attempt,
                cost=round(cost, 6),
            )
            self.ledger.record(result)
            return result

        # Unreachable: the loop either returns or raises.
        self.ledger.record_failure()
        raise last_error or LLMError("http_error", "调用失败且未记录原因")

    def complete_json(
        self,
        messages: List[Dict[str, str]],
        *,
        max_tokens: int = 0,
        temperature: Optional[float] = None,
    ) -> Tuple[Optional[Dict[str, Any]], LLMResult]:
        """Completion in JSON mode, parsed leniently.

        Returns ``(None, result)`` when the body is not usable JSON — an empty parse is a
        *recorded outcome* (the caller can report "the model produced nothing"), not an
        exception, because with a reasoning model an under-budget call legitimately answers
        with emptiness.
        """

        result = self.complete(messages, max_tokens=max_tokens, temperature=temperature, json_mode=True)
        return extract_json(result.content), result


# --------------------------------------------------------------------------- helpers

def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """Pull one JSON object out of a model reply.

    Tolerant on purpose: JSON mode usually returns a bare object, but a fenced block or a
    stray sentence in front of it costs nothing to survive.
    """

    if not text or not text.strip():
        return None
    body = text.strip()
    if body.startswith("```"):
        body = body.split("```", 2)[1] if body.count("```") >= 2 else body.lstrip("`")
        if body.lstrip().lower().startswith("json"):
            body = body.lstrip()[4:]
        body = body.strip()
    try:
        parsed = json.loads(body)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass

    start = body.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(body)):
        char = body[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    parsed = json.loads(body[start : index + 1])
                except ValueError:
                    return None
                return parsed if isinstance(parsed, dict) else None
    return None


_CLIENT: Optional[LLMClient] = None
_CLIENT_LOCK = threading.Lock()


def client() -> LLMClient:
    """Process-wide client (so the ledger accumulates across requests)."""

    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = LLMClient()
        return _CLIENT


def reset_client() -> None:
    """Drop the cached client — used by tests that change the environment."""

    global _CLIENT
    with _CLIENT_LOCK:
        _CLIENT = None


def ping(cli: Optional[LLMClient] = None) -> Dict[str, Any]:
    """One tiny round trip, reported as a health check.

    The prompt asks for a fixed token so the assertion is about *transport*, not model
    quality: if content is empty we say so, because that is the exact failure mode a small
    budget produces on this reasoning endpoint.
    """

    cli = cli or client()
    result = cli.complete(
        [{"role": "user", "content": "只回复两个字：就绪"}],
        max_tokens=MIN_COMPLETION_BUDGET,
        temperature=0.0,
    )
    return {
        "ok": bool(result.content.strip()),
        "model": result.model,
        "reply": result.content.strip()[:80],
        "latency_s": round(result.latency_s, 3),
        "tokens_in": result.tokens_in,
        "tokens_out": result.tokens_out,
        "reasoning_tokens": result.reasoning_tokens,
        "finish_reason": result.finish_reason,
        "note": "" if result.content.strip() else (
            "响应返回 200 但 content 为空：该模型为推理模型，推理 token 占用 max_tokens 预算，"
            "预算过小时会先耗尽再没机会输出正文"
        ),
    }
