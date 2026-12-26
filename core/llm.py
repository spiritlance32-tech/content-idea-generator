"""LLM provider abstraction supporting Groq, Gemini API failover, JSON auto-retry, and demo mode."""

from __future__ import annotations

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Optional

GROQ_CHAT_URL = "https://api.groq.com/openai/v1/chat/completions"

GROQ_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "qwen/qwen3.8-27b",
]

GEMINI_MODELS = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gemini-4-neon",
    "gemini-4-helium",
]

AVAILABLE_MODELS = GROQ_MODELS + GEMINI_MODELS

GEMINI_FALLBACK_ORDER = [
    "gemini-helium",
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
]


def _build_ssl_context() -> ssl.SSLContext:
    """Use certifi CA bundle when available (fixes macOS Python 3.11 SSL errors)."""
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


class LLMClient:
    """Routes structured JSON generation to Groq or Gemini with retries and failover."""

    def __init__(
        self,
        demo: bool = False,
        model: Optional[str] = None,
        min_interval_seconds: float = 4.5,
    ) -> None:
        self.demo = demo
        self.env_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()

        if model:
            self.model = model.strip()
        elif self.env_provider == "groq" or (self.groq_api_key and not self.gemini_api_key):
            self.model = os.getenv("GROQ_MODEL", GROQ_MODELS[0]).strip()
        else:
            self.model = os.getenv("GEMINI_MODEL", GEMINI_MODELS[0]).strip()

        self.provider = (
            "groq"
            if (self.model in GROQ_MODELS or "/" in self.model or self.env_provider == "groq")
            else "gemini"
        )
        self.min_interval_seconds = 1.0 if self.provider == "groq" else min_interval_seconds
        self._last_call_ts = 0.0
        self._gemini_client = None
        self._ssl_ctx = _build_ssl_context() if (not self.demo and self.provider == "groq") else None

        if not self.demo:
            if self.provider == "groq":
                if not self.groq_api_key:
                    raise RuntimeError(
                        "GROQ_API_KEY not found! Add your free key from console.groq.com "
                        "to .env or .streamlit/secrets.toml, switch to a Gemini model, or turn on Demo mode."
                    )
            else:
                if not self.gemini_api_key:
                    raise RuntimeError(
                        "GEMINI_API_KEY not found! Add it to .env or .streamlit/secrets.toml, "
                        "switch to a Groq model, or turn on Demo mode."
                    )
                try:
                    from google import genai  # type: ignore

                    self._gemini_client = genai.Client(api_key=self.gemini_api_key)
                except ImportError as exc:
                    raise RuntimeError(
                        "google-genai is not installed. Run `pip install -r requirements.txt` "
                        "or turn on Demo mode."
                    ) from exc

    def _pace(self) -> None:
        elapsed = time.monotonic() - self._last_call_ts
        wait = self.min_interval_seconds - elapsed
        if self._last_call_ts > 0 and wait > 0:
            time.sleep(wait)

    def _retry_delay(self, exc: Exception, attempt: int) -> float:
        msg = str(exc)
        match = re.search(r"retry in (\d+(?:\.\d+)?)s", msg, flags=re.IGNORECASE)
        if match:
            return min(65.0, float(match.group(1)) + 2.0)
        return min(60.0, float(2 ** (attempt + 2)))

    def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        demo_factory: Callable[[], Dict[str, Any]],
        temperature: float = 0.7,
        max_retries: int = 4,
    ) -> Dict[str, Any]:
        """Generate structured JSON from Groq or Gemini with smart retries."""
        if self.demo:
            return demo_factory()

        if self.provider == "groq":
            return self._generate_groq_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                temperature=temperature,
                max_retries=max_retries,
            )

        return self._generate_gemini_json(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=temperature,
            max_retries=max_retries,
        )

    def _generate_groq_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_retries: int,
    ) -> Dict[str, Any]:
        strict_system = (
            f"{system_prompt}\n\n"
            "Return ONLY a single valid JSON object. "
            "No markdown fences, no commentary, no trailing commas. "
            "Escape any double quotes inside strings, and separate all fields and array items with commas."
        )
        payload: Dict[str, Any] = {
            "model": self.model,
            "temperature": temperature if temperature > 0 else 1e-8,
            "max_tokens": 16384,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": strict_system},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self.groq_api_key}",
            "Content-Type": "application/json",
            "User-Agent": "social-media-campaign-agent/1.0",
        }

        last_exc: Exception | None = None
        for attempt in range(max_retries + 1):
            body = json.dumps(payload).encode("utf-8")
            try:
                self._pace()
                req = urllib.request.Request(GROQ_CHAT_URL, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=180, context=self._ssl_ctx) as resp:
                    raw = resp.read().decode("utf-8")
                self._last_call_ts = time.monotonic()
                data = json.loads(raw)
                content = data["choices"][0]["message"]["content"]
                return _extract_json(content)
            except urllib.error.HTTPError as exc:
                self._last_call_ts = time.monotonic()
                err_text = exc.read().decode("utf-8", errors="ignore")
                if exc.code == 400 and ("response_format" in err_text or "json_validate_failed" in err_text):
                    # Lower temperature & retry cleanly; only drop response_format if the provider rejects the parameter
                    payload["temperature"] = max(0.2, float(payload["temperature"]) - 0.2)
                    if "response_format" in err_text and "json_validate_failed" not in err_text:
                        payload.pop("response_format", None)
                    last_exc = RuntimeError(f"Groq HTTP {exc.code}: {err_text[:400]}")
                    continue
                if exc.code not in (429, 500, 502, 503, 504) or attempt == max_retries:
                    raise RuntimeError(f"Groq API error ({exc.code}): {err_text[:500]}") from exc
                last_exc = exc
                time.sleep(self._retry_delay(RuntimeError(err_text), attempt))
            except ValueError as exc:
                # Model returned malformed JSON -> cool down temperature and retry
                self._last_call_ts = time.monotonic()
                last_exc = exc
                if attempt == max_retries:
                    raise
                payload["temperature"] = max(0.2, float(payload["temperature"]) - 0.2)
                continue
            except (urllib.error.URLError, KeyError, IndexError) as exc:
                self._last_call_ts = time.monotonic()
                if attempt == max_retries:
                    raise
                last_exc = exc
                time.sleep(self._retry_delay(exc, attempt))

        if last_exc:
            raise last_exc
        raise RuntimeError("Unexpected Groq retry loop exit")

    def _generate_gemini_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        max_retries: int,
    ) -> Dict[str, Any]:
        from google.genai import errors, types  # type: ignore

        candidates = [self.model] + [m for m in GEMINI_FALLBACK_ORDER if m != self.model]
        last_exc: Exception | None = None

        for model_name in candidates:
            for attempt in range(max_retries + 1):
                try:
                    self._pace()
                    response = self._gemini_client.models.generate_content(
                        model=model_name,
                        contents=user_prompt,
                        config=types.GenerateContentConfig(
                            system_instruction=system_prompt,
                            temperature=temperature,
                            response_mime_type="application/json",
                        ),
                    )
                    self._last_call_ts = time.monotonic()
                    return _extract_json((response.text or "").strip())
                except (ValueError, errors.ServerError, errors.APIError) as exc:
                    self._last_call_ts = time.monotonic()
                    if isinstance(exc, ValueError):
                        last_exc = exc
                        if attempt == max_retries:
                            break
                        continue
                    code = getattr(exc, "code", None)
                    last_exc = exc
                    if code == 404:
                        break
                    if code in (429, 503):
                        if attempt == min(1, max_retries):
                            break
                        time.sleep(self._retry_delay(exc, attempt))
                        continue
                    if code not in (500, 502, 504) or attempt == max_retries:
                        raise
                    time.sleep(self._retry_delay(exc, attempt))

        if last_exc:
            raise last_exc
        raise RuntimeError("Unexpected Gemini retry loop exit")


def _extract_json(text: str) -> Dict[str, Any]:
    """Safely parse JSON even if wrapped in code fences, prose, control chars, or trailing commas."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]

    # Remove trailing commas before } or ]
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    # Remove stray control chars (except \n, \r, \t)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", cleaned)

    try:
        parsed = json.loads(cleaned, strict=False)
        return parsed if isinstance(parsed, dict) else {"items": parsed}
    except json.JSONDecodeError as exc:
        raise ValueError(f"Model did not return valid JSON:\n{text[:500]}") from exc
