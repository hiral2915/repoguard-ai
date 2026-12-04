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


class ProposalOutputError(ProviderError):
    """A structured completion can be retried with a shorter response request."""


class ResponseJSONError(ProviderError):
    """The provider response envelope could not be decoded."""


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
            raise ResponseJSONError("Provider returned invalid JSON.") from None
    raise ProviderError("Provider request did not complete.")


def complete(provider, model, key, system, prompt, output_budget, schema, *, structured_gemini=False):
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
        generation = {"responseMimeType": "application/json", "maxOutputTokens": output_budget}
        if structured_gemini:
            generation["responseJsonSchema"] = schema
        try:
            data = request_json("POST", url, {"x-goog-api-key": key}, {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": generation,
            }, retries=not structured_gemini)
        except ResponseJSONError:
            if structured_gemini:
                raise ProposalOutputError("Gemini returned a malformed response envelope") from None
            raise
        if structured_gemini:
            validate_gemini_candidate(data)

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
        if not isinstance(reply, str) or (structured_gemini and not reply.strip()) or len(reply.encode()) > 24 * 1024:
            raise ValueError
        return reply, dict(zip(("input_tokens", "output_tokens"),
                               (value if type(value) is int and value >= 0 else None for value in usage)))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        if structured_gemini:
            raise ProposalOutputError("Gemini returned no usable JSON text") from None
        raise ProviderError("Provider returned an empty, blocked, or unsupported response.") from None


def validate_gemini_candidate(data):
    try:
        reason = data["candidates"][0]["finishReason"]
    except (KeyError, IndexError, TypeError):
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        if isinstance(feedback, dict) and feedback.get("blockReason"):
            raise ProviderError("Gemini blocked the proposal request.")
        raise ProposalOutputError("Gemini returned no complete proposal candidate") from None
    if reason == "MAX_TOKENS":
        raise ProposalOutputError("Gemini truncated the proposal at the output token limit")
    if reason != "STOP":
        raise ProviderError("Gemini stopped generation before completing the proposal.")
