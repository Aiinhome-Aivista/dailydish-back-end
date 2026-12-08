"""Universal Dynamic LLM Service for DailyDish.
Routes LLM calls according to database scenario assignments with short TTL caching,
automatic fallback across active providers, and .env fallback when DB has no providers yet.
"""
import json
import os
import re
import time
import requests
from database.db import get_db_connection


class LLMUnavailableError(Exception):
    """Raised when no configured LLM provider can be reached or authenticated."""


# Short TTL in-memory cache so admin updates take effect quickly without hitting DB every call
_CACHE_TTL_SECONDS = 10
_last_cache_time = 0.0
_scenario_cache = {}


def clear_routing_cache():
    """Clears the scenario routing cache so admin updates take effect immediately."""
    global _last_cache_time, _scenario_cache
    _last_cache_time = 0.0
    _scenario_cache = {}


def _row_to_provider_cfg(row: dict, temperature: float = 0.30, max_tokens: int = 2048) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "provider": (row.get("provider_type") or "gemini").lower().strip(),
        "base_url": row.get("base_url"),
        "api_key": row.get("api_key"),
        "model_name": row.get("model_name"),
        "timeout": int(row.get("timeout_seconds") or 600),
        "temperature": float(temperature) if temperature is not None else 0.30,
        "max_tokens": int(max_tokens) if max_tokens else 2048,
    }


def get_scenario_llm_config(scenario: str = "recipe_generation") -> dict | None:
    """Fetches the assigned LLM provider for a given scenario from MySQL with short TTL caching."""
    global _last_cache_time, _scenario_cache
    now = time.time()
    if (now - _last_cache_time) < _CACHE_TTL_SECONDS and scenario in _scenario_cache:
        return _scenario_cache[scenario]

    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return None
        cursor = conn.cursor(dictionary=True)

        # 1. Try scenario-specific assignment
        cursor.execute(
            """
            SELECT c.*, a.temperature, a.max_tokens
            FROM llm_scenario_assignments a
            JOIN llm_config c ON c.id = a.provider_id
            WHERE a.scenario = %s
            LIMIT 1
            """,
            (scenario,),
        )
        row = cursor.fetchone()

        # 2. Fallback to first active provider, then any provider
        if not row:
            cursor.execute("SELECT * FROM llm_config WHERE is_active = 1 ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()
        if not row:
            cursor.execute("SELECT * FROM llm_config ORDER BY id ASC LIMIT 1")
            row = cursor.fetchone()

        cursor.close()
        if row:
            cfg = _row_to_provider_cfg(
                row,
                temperature=row.get("temperature", 0.30),
                max_tokens=row.get("max_tokens", 2048),
            )
            _scenario_cache[scenario] = cfg
            _last_cache_time = now
            return cfg
    except Exception as e:
        print(f"[LLM WARNING] Failed to fetch scenario config for '{scenario}': {e}", flush=True)
    finally:
        if conn and conn.is_connected():
            conn.close()

    return None


def get_all_active_providers() -> list:
    """Returns all active LLM configurations ordered by database ID ascending."""
    conn = None
    try:
        conn = get_db_connection()
        if not conn:
            return []
        cursor = conn.cursor(dictionary=True)
        cursor.execute("SELECT * FROM llm_config WHERE is_active = 1 ORDER BY id ASC")
        rows = cursor.fetchall()
        cursor.close()
        return [_row_to_provider_cfg(r) for r in rows]
    except Exception as e:
        print(f"[LLM WARNING] Failed to fetch active providers: {e}", flush=True)
        return []
    finally:
        if conn and conn.is_connected():
            conn.close()


def _get_env_fallback_candidates(scenario: str) -> list:
    """Fallback to .env credentials if the llm_config table is still empty."""
    candidates = []
    active_env = (os.getenv("ACTIVE_LLM") or "").lower().strip()
    mistral_url = os.getenv("MISTRAL_API_URL")
    mistral_model = os.getenv("MISTRAL_MODEL")
    gemini_key = os.getenv("GEMINI_API_KEY")
    gemini_model = os.getenv("MODEL_NAME", "gemini-2.5-flash")

    local_cfg = None
    if mistral_url and mistral_model:
        local_cfg = {
            "id": "env-local",
            "name": "ENV Local Ollama",
            "provider": "mistral_local",
            "base_url": mistral_url,
            "api_key": None,
            "model_name": mistral_model,
            "timeout": 700,
            "temperature": 0.30,
            "max_tokens": 4000,
        }

    gemini_cfg = None
    if gemini_key:
        gemini_cfg = {
            "id": "env-gemini",
            "name": "ENV Gemini",
            "provider": "gemini",
            "base_url": None,
            "api_key": gemini_key,
            "model_name": gemini_model,
            "timeout": 120,
            "temperature": 0.30,
            "max_tokens": 4000,
        }

    if scenario == "image_prompt" and gemini_cfg:
        candidates.append(gemini_cfg)
        if local_cfg:
            candidates.append(local_cfg)
    elif "gemini" in active_env and gemini_cfg:
        candidates.append(gemini_cfg)
        if local_cfg:
            candidates.append(local_cfg)
    else:
        if local_cfg:
            candidates.append(local_cfg)
        if gemini_cfg:
            candidates.append(gemini_cfg)

    return candidates


# ============================================================
# Provider Callers
# ============================================================

def _raise_for_provider_status(res: requests.Response, provider_label: str):
    """Raises LLMUnavailableError with the actual API error message instead of a generic HTTP status."""
    if res.status_code < 400:
        return
    detail = ""
    try:
        err_json = res.json()
        if isinstance(err_json, dict):
            err_obj = err_json.get("error")
            if isinstance(err_obj, dict):
                detail = err_obj.get("message") or str(err_obj)
            elif err_obj:
                detail = str(err_obj)
            else:
                detail = err_json.get("message") or err_json.get("detail") or str(err_json)
        else:
            detail = str(err_json)
    except Exception:
        detail = (res.text or "").strip()

    detail = (detail or res.reason or "Unknown error").strip()
    raise LLMUnavailableError(f"{provider_label} HTTP {res.status_code}: {detail}")


def _call_gemini(
    messages: list,
    json_mode: bool,
    temperature: float,
    api_key: str,
    model_name: str,
    base_url: str = None,
    max_tokens: int = 2048,
    timeout: int = 120,
) -> str:
    if not api_key:
        raise LLMUnavailableError("Gemini API Key is missing.")
    if not model_name:
        raise LLMUnavailableError("Gemini Model Name is missing.")

    if base_url and base_url.strip():
        target_url = base_url.strip()
        if "{model}" in target_url:
            target_url = target_url.replace("{model}", model_name)
        if "key=" not in target_url:
            sep = "&" if "?" in target_url else "?"
            target_url = f"{target_url}{sep}key={api_key}"
    else:
        target_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={api_key}"

    system_parts = []
    contents = []
    for msg in messages:
        role = msg.get("role")
        content = msg.get("content", "")
        if role == "system":
            system_parts.append({"text": content})
        elif role in ("assistant", "model"):
            contents.append({"role": "model", "parts": [{"text": content}]})
        else:
            contents.append({"role": "user", "parts": [{"text": content}]})

    generation_config = {}
    if temperature is not None:
        generation_config["temperature"] = temperature
    if max_tokens:
        generation_config["maxOutputTokens"] = max_tokens
    if json_mode:
        generation_config["responseMimeType"] = "application/json"

    payload = {
        "contents": contents,
        "generationConfig": generation_config,
    }
    if system_parts:
        payload["systemInstruction"] = {"parts": system_parts}

    res = requests.post(target_url, json=payload, headers={"Content-Type": "application/json"}, timeout=timeout)
    _raise_for_provider_status(res, "Gemini")
    data = res.json()
    candidates = data.get("candidates") or []
    if not candidates:
        raise LLMUnavailableError("Gemini returned no candidates.")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    return text


def _call_ollama_local(
    messages: list,
    json_mode: bool,
    temperature: float,
    model_name: str,
    base_url: str = None,
    max_tokens: int = None,
    timeout: int = 600,
) -> str:
    if not base_url or not base_url.strip():
        raise LLMUnavailableError("Base URL is missing in database provider configuration for Ollama/Local LLM.")
    if not model_name:
        raise LLMUnavailableError("Model Name is missing for Ollama/Local LLM.")

    resolved_url = base_url.strip()
    options = {}
    if temperature is not None:
        options["temperature"] = temperature
    if max_tokens:
        options["num_predict"] = max_tokens

    payload = {
        "model": model_name,
        "messages": messages,
        "stream": False,
    }
    if options:
        payload["options"] = options
    if json_mode:
        payload["format"] = "json"

    res = requests.post(resolved_url, json=payload, timeout=timeout)
    _raise_for_provider_status(res, "Ollama/Local")
    data = res.json()
    return data.get("message", {}).get("content", "").strip()


def _call_openai_compatible(
    messages: list,
    json_mode: bool,
    temperature: float,
    api_key: str,
    model_name: str,
    base_url: str = None,
    max_tokens: int = None,
    timeout: int = 120,
) -> str:
    if not base_url or not base_url.strip():
        raise LLMUnavailableError("Base URL is missing in database provider configuration.")
    if not model_name:
        raise LLMUnavailableError("Model Name is missing for OpenAI-compatible provider.")

    target_url = base_url.strip()
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {
        "model": model_name,
        "messages": messages,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if max_tokens:
        payload["max_tokens"] = max_tokens
    if json_mode:
        payload["response_format"] = {"type": "json_object"}

    res = requests.post(target_url, json=payload, headers=headers, timeout=timeout)
    _raise_for_provider_status(res, "OpenAI/Custom")
    data = res.json()
    return data["choices"][0]["message"]["content"].strip()


def _call_claude(
    messages: list,
    json_mode: bool,
    temperature: float,
    api_key: str,
    model_name: str,
    base_url: str = None,
    max_tokens: int = 2048,
    timeout: int = 120,
) -> str:
    if not base_url or not base_url.strip():
        raise LLMUnavailableError("Base URL is missing in database provider configuration for Claude.")
    if not api_key:
        raise LLMUnavailableError("Anthropic API Key is missing.")
    if not model_name:
        raise LLMUnavailableError("Claude Model Name is missing.")

    target_url = base_url.strip()
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    system_text = None
    claude_messages = []
    for msg in messages:
        if msg.get("role") == "system":
            system_text = msg.get("content")
        else:
            claude_messages.append({"role": msg.get("role", "user"), "content": msg.get("content", "")})

    payload = {
        "model": model_name,
        "max_tokens": max_tokens or 2048,
        "messages": claude_messages,
    }
    if temperature is not None:
        payload["temperature"] = temperature
    if system_text:
        payload["system"] = system_text

    res = requests.post(target_url, headers=headers, json=payload, timeout=timeout)
    _raise_for_provider_status(res, "Claude")
    return res.json()["content"][0]["text"].strip()


def execute_provider_call(provider_cfg: dict, messages: list, json_mode: bool = False, temperature: float = None, max_tokens: int = None) -> str:
    """Executes a single LLM call using the supplied provider config dict."""
    active_provider = str(provider_cfg.get("provider") or "gemini").lower().strip()
    effective_temp = temperature if temperature is not None else provider_cfg.get("temperature", 0.30)
    effective_max_tokens = max_tokens if max_tokens is not None else provider_cfg.get("max_tokens", 2048)
    effective_timeout = int(provider_cfg.get("timeout") or 600)
    model_name = provider_cfg.get("model_name")
    base_url = provider_cfg.get("base_url")
    api_key = provider_cfg.get("api_key")

    if "gemini" in active_provider:
        return _call_gemini(
            messages, json_mode, effective_temp, api_key, model_name,
            base_url=base_url, max_tokens=effective_max_tokens, timeout=effective_timeout
        )
    elif "mistral_local" in active_provider or "local" in active_provider or active_provider == "ollama":
        return _call_ollama_local(
            messages, json_mode, effective_temp, model_name,
            base_url=base_url, max_tokens=effective_max_tokens, timeout=effective_timeout
        )
    elif "mistral" in active_provider:
        return _call_openai_compatible(
            messages, json_mode, effective_temp, api_key, model_name,
            base_url=base_url,
            max_tokens=effective_max_tokens, timeout=effective_timeout
        )
    elif "claude" in active_provider or "anthropic" in active_provider:
        return _call_claude(
            messages, json_mode, effective_temp, api_key, model_name,
            base_url=base_url, max_tokens=effective_max_tokens, timeout=effective_timeout
        )
    else:
        # Handles openai, groq, openrouter, deepseek, together, xai, vllm, lmstudio, etc.
        return _call_openai_compatible(
            messages, json_mode, effective_temp, api_key, model_name,
            base_url=base_url,
            max_tokens=effective_max_tokens, timeout=effective_timeout
        )


def call_llm_chat(
    messages: list,
    json_mode: bool = False,
    temperature: float = None,
    max_tokens: int = None,
    scenario: str = "recipe_generation",
) -> str:
    """Routes a chat completion call to the scenario's assigned DB provider with automatic fallback."""
    primary_cfg = get_scenario_llm_config(scenario)
    active_providers = get_all_active_providers()

    candidates = []
    if primary_cfg:
        candidates.append(primary_cfg)
    for p in active_providers:
        if not any(c.get("id") == p.get("id") for c in candidates):
            candidates.append(p)

    # If DB has no providers yet, fall back to .env so existing functionality keeps working
    if not candidates:
        candidates = _get_env_fallback_candidates(scenario)

    if not candidates:
        raise LLMUnavailableError(f"No LLM provider configured in database or .env for scenario '{scenario}'.")

    last_error = None
    for idx, cfg in enumerate(candidates):
        p_name = cfg.get("name", "Unknown")
        p_type = cfg.get("provider", "Unknown")
        m_name = cfg.get("model_name", "Default")
        b_url = cfg.get("base_url") or "Cloud Native"

        if idx > 0:
            print(f"[LLM FALLBACK] Switching to '{p_name}' ({p_type}) | Model: '{m_name}' | URL: '{b_url}'", flush=True)
        else:
            print(f"[LLM ROUTING] Scenario: '{scenario}' -> '{p_name}' ({p_type}) | Model: '{m_name}' | URL: '{b_url}'", flush=True)

        try:
            res = execute_provider_call(cfg, messages, json_mode=json_mode, temperature=temperature, max_tokens=max_tokens)
            if res and res.strip():
                print(f"[LLM SUCCESS] '{p_name}' ({m_name}) responded.", flush=True)
                return res.strip()
        except Exception as e:
            last_error = e
            print(f"[LLM ERROR] '{p_name}' ({m_name}) failed: {e}", flush=True)

    raise LLMUnavailableError(f"All LLM providers failed for scenario '{scenario}'. Last error: {last_error}")


def call_llm(
    prompt: str,
    json_mode: bool = False,
    temperature: float = None,
    max_tokens: int = None,
    scenario: str = "recipe_generation",
    system_prompt: str = None,
) -> str:
    """Convenience wrapper for single-prompt calls."""
    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.append({"role": "user", "content": prompt})
    return call_llm_chat(messages, json_mode=json_mode, temperature=temperature, max_tokens=max_tokens, scenario=scenario)


def clean_json_response(raw_text: str):
    """Strips markdown code fences and parses JSON cleanly."""
    text = (raw_text or "").strip()
    if text.startswith("```json"):
        text = text[7:]
    elif text.startswith("```"):
        text = text[3:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try extracting outermost object or array
    obj_start, obj_end = text.find("{"), text.rfind("}")
    arr_start, arr_end = text.find("["), text.rfind("]")

    if arr_start != -1 and arr_end > arr_start and (obj_start == -1 or arr_start < obj_start):
        try:
            return json.loads(text[arr_start : arr_end + 1])
        except json.JSONDecodeError:
            pass

    if obj_start != -1 and obj_end > obj_start:
        try:
            return json.loads(text[obj_start : obj_end + 1])
        except json.JSONDecodeError:
            pass

    # Remove markdown links and retry
    cleaned = re.sub(r'\[([^\]]+)\]\([^\)]+\)', r'\1', text)
    return json.loads(cleaned)
