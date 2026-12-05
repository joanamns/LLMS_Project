"""Safe metadata only. Request and response content stay out of diagnostics."""
from collections.abc import Mapping
from datetime import datetime, timezone
import re

from httpx import RequestError, TimeoutException


HTTP_ERRORS = {
    401: ("authentication", "Gemini rejected the API credentials."),
    403: ("authentication", "Gemini denied access. Check the API key and project permissions."),
    404: ("not_found", "Gemini could not find the requested resource. Check the configured model and its availability."),
    429: ("rate_limit_or_quota", "Gemini returned HTTP 429. Check project rate limits and quota. The limit window is unknown."),
    503: ("provider_unavailable", "Gemini was temporarily unavailable (HTTP 503)."),
    504: ("provider_deadline", "Gemini returned a deadline error (HTTP 504)."),
}
LOCAL_ERRORS = {
    "request_budget": "The configured request limit was reached before invoking Gemini.",
    "missing_api_key": "GOOGLE_API_KEY is missing. No Gemini request was made for this operation.",
    "local_setup": "Local configuration or a dependency prevented this operation.",
    "research_index": "The local research index could not be opened or queried for this operation.",
    "structured_output": "The provider returned, but the structured response could not be parsed.",
    "validation": "The parsed response failed Pydantic validation.",
}


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat()


def quota_details(chain):
    """Infer a window only from a structured Google QuotaFailure identifier."""
    windows = set()
    for error in chain:
        body = getattr(error, "details", None)
        if not isinstance(body, Mapping):
            continue
        body = body.get("error", body)
        if not isinstance(body, Mapping) or not isinstance(body.get("details"), list):
            continue
        for detail in body["details"]:
            if not isinstance(detail, Mapping) or detail.get("@type") != "type.googleapis.com/google.rpc.QuotaFailure":
                continue
            violations = detail.get("violations")
            for violation in violations if isinstance(violations, list) else ():
                identifier = violation.get("quotaId", "") if isinstance(violation, Mapping) else ""
                match = re.search(r"Per(Day|Minute|Second)(?=[A-Z]|$)", identifier) if isinstance(identifier, str) else None
                if match:
                    windows.add(match[1])
    if windows == {"Day"}:
        return "daily_quota", "Gemini reported a daily quota violation (HTTP 429)."
    if windows and windows <= {"Minute", "Second"}:
        return "rate_limit", "Gemini reported a short-window rate limit (HTTP 429)."
    return HTTP_ERRORS[429]


def error_details(exc, category=None):
    cause = exc.__cause__
    chain = (exc, cause) if cause else (exc,)
    status = next((code for error in chain for code in (
        getattr(error, "code", None), getattr(error, "status_code", None),
        getattr(getattr(error, "response", None), "status_code", None),
    ) if type(code) is int and 400 <= code <= 599), None)
    if category:
        return status, category, LOCAL_ERRORS[category]
    if status is None:
        # Older wrappers or fixtures may supply only a status in their exception text.
        match = re.search(r"(?:^|\bHTTP\s+)(401|403|404|429|503|504)\b", str(exc).strip(), re.I)
        status = int(match[1]) if match else None
    if status == 429:
        return status, *quota_details(chain)
    if status in HTTP_ERRORS:
        return (status, *HTTP_ERRORS[status])
    if status is not None:
        category = "provider_error" if status >= 500 else "provider_request_error"
        return status, category, f"Gemini returned HTTP {status}."
    if any(isinstance(error, (TimeoutError, TimeoutException)) for error in chain):
        return None, "local_timeout", "The client timed out waiting for Gemini."
    if any(isinstance(error, (ConnectionError, RequestError)) for error in chain):
        return None, "network", "The client could not complete the network exchange with Gemini."
    return None, "unknown", "The operation failed. No safe provider error detail is available."


def token_usage(message):
    usage = getattr(message, "usage_metadata", None) or {}
    metadata = getattr(message, "response_metadata", None) or {}
    provider_usage = metadata.get("usage_metadata") or metadata.get("token_usage") or {}
    fields = {
        "input_tokens": ("input_tokens", "prompt_tokens", "prompt_token_count"),
        "output_tokens": ("output_tokens", "completion_tokens", "candidates_token_count"),
        "total_tokens": ("total_tokens", "total_token_count"),
        "cached_input_tokens": ("cached_content_token_count",),
        "reasoning_tokens": ("thoughts_token_count",),
    }
    result = {}
    for field, keys in fields.items():
        count = next((data[key] for data in (usage, provider_usage) if isinstance(data, Mapping)
                      for key in keys if type(data.get(key)) is int and data[key] >= 0), None)
        if count is not None:
            result[field] = count
    for field, allowed in (("input_token_details", ("cache_read", "cache_creation", "audio")),
                           ("output_token_details", ("reasoning", "audio"))):
        details = usage.get(field) if isinstance(usage, Mapping) else None
        if isinstance(details, Mapping):
            counts = {k: details[k] for k in allowed if type(details.get(k)) is int and details[k] >= 0}
            if counts:
                result[field] = counts
    return result or None
