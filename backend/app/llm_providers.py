"""Small HTTP adapters. Endpoints are fixed and no provider tools are enabled."""
import json
from time import monotonic, sleep
from urllib.parse import quote

import httpx

PROVIDERS = ("ollama", "gemini", "openai", "anthropic")
OLLAMA = "http://127.0.0.1:11434"
MAX_RESPONSE = 256 * 1024


class ProviderError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def request_json(method, url, headers=None, payload=None, *, timeout=35, retries=True):
    deadline = monotonic() + timeout
    with httpx.Client(timeout=httpx.Timeout(timeout, connect=3), follow_redirects=False, trust_env=False) as client:
        try:
            for attempt in range(2 if retries else 1):
                with client.stream(method, url, headers=headers, json=payload) as response:
                    status = response.status_code
                    if status in {429, 502, 503, 504} and not attempt and retries:
                        sleep(0.35)
                        continue
                    if status in {401, 403}:
                        raise ProviderError("Provider rejected the configured credential or model access.")
                    if status == 429:
                        raise ProviderError("Provider rate limit or quota reached.", 503)
                    if status >= 500:
                        raise ProviderError("Provider is temporarily unavailable.", 503)
                    if status >= 300:
                        raise ProviderError("Provider rejected the request. Check the model and its settings.")
                    data = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        if len(data) + len(chunk) > MAX_RESPONSE or monotonic() >= deadline:
                            raise ProviderError("Provider response exceeded its size or time budget.")
                        data.extend(chunk)
                    return json.loads(data)
        except httpx.TimeoutException:
            raise ProviderError("Provider request timed out.", 504) from None
        except httpx.HTTPError:
            raise ProviderError("Could not connect to the provider.", 503) from None
        except (ValueError, RecursionError):
            raise ProviderError("Provider returned invalid JSON.") from None
    raise ProviderError("Provider request did not complete.")


def complete(provider, model, key, system, prompt, output_budget, schema):
    messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    if provider == "ollama":
        data = request_json("POST", OLLAMA + "/api/chat", timeout=90, payload={
            "model": model, "messages": messages, "stream": False, "format": schema,
            "options": {"num_predict": output_budget, "num_ctx": 8192, "temperature": 0},
        })
    elif provider == "openai":
        data = request_json("POST", "https://api.openai.com/v1/chat/completions",
                            {"Authorization": "Bearer " + key},
                            {"model": model, "messages": messages, "response_format": {"type": "json_object"},
                             "max_completion_tokens": output_budget})
    elif provider == "anthropic":
        data = request_json("POST", "https://api.anthropic.com/v1/messages",
                            {"x-api-key": key, "anthropic-version": "2023-06-01"},
                            {"model": model, "system": system, "messages": messages[1:], "max_tokens": output_budget})
    else:
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + quote(model, safe="") + ":generateContent"
        data = request_json("POST", url, {"x-goog-api-key": key}, {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "maxOutputTokens": output_budget},
        })

    try:
        if provider == "ollama":
            reply = data["message"]["content"]
            usage = (data.get("prompt_eval_count"), data.get("eval_count"))
        elif provider == "openai":
            reply = data["choices"][0]["message"]["content"]
            usage = tuple((data.get("usage") or {}).get(name) for name in ("prompt_tokens", "completion_tokens"))
        elif provider == "anthropic":
            reply = "".join(item["text"] for item in data["content"] if item["type"] == "text")
            usage = tuple((data.get("usage") or {}).get(name) for name in ("input_tokens", "output_tokens"))
        else:
            reply = "".join(item.get("text", "") for item in data["candidates"][0]["content"]["parts"]
                            if not item.get("thought"))
            usage = tuple((data.get("usageMetadata") or {}).get(name) for name in ("promptTokenCount", "candidatesTokenCount"))
        if not isinstance(reply, str) or len(reply.encode()) > 24 * 1024:
            raise ValueError
        return reply, dict(zip(("input_tokens", "output_tokens"),
                               (value if type(value) is int and value >= 0 else None for value in usage)))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise ProviderError("Provider returned an empty, blocked, or unsupported response.") from None
