"""One bounded tool round followed by native Pydantic structured output."""
import json
import os
import re
import time
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import ValidationError

from .diagnostics import error_details, token_usage, utc_timestamp
from .schemas import Research


class ExecutionError(Exception):
    pass


def safe_error(exc):
    if isinstance(exc, ExecutionError):
        return str(exc)
    code, category, _ = error_details(exc)
    if type(code) is int and 500 <= code <= 599:
        if code == 504:
            return "Gemini timed out (HTTP 504). When ready, select New dream to try again."
        return f"Gemini encountered a server error (HTTP {code}). Try a new dream investigation in a few minutes."
    text = str(exc).lower()
    if code == 429 or any(x in text for x in ("429", "quota", "resource_exhausted", "rate limit")):
        return "Gemini quota/rate limit reached. Wait and retry manually; no automatic retry or paid fallback."
    if code in (401, 403) or any(x in text for x in ("401", "403", "api_key_invalid", "api key not valid")):
        return "Gemini rejected the API credentials or access. Check your local API configuration."
    if code == 404 or any(x in text for x in ("model_not_found", "not supported for generatecontent")):
        return "The configured Gemini model is unavailable. Check GEMINI_MODEL and model access for your account."
    if category == "local_timeout" or "timeout" in text or "timed out" in text:
        return "The request timed out. Retry manually when ready."
    if category == "network":
        return "Gemini could not be reached. Check your network connection."
    return f"Execution stopped ({type(exc).__name__}). Check setup/index and structured schema; no automatic retry."


def redact_text(text):
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GITHUB_TOKEN", "GH_TOKEN"):
        key = os.getenv(name)
        if key:
            text = text.replace(key, "[REDACTED]")
    return re.sub(r"AIza[\w-]{20,}|gh[pousr]_[\w-]{20,}|github_pat_[\w-]{20,}|(?i:\bBearer)\s+[\w.~-]+",
                  "[REDACTED]", text)


def redact(value):
    return redact_text(json.dumps(value, ensure_ascii=False, default=str))


def inspect_message(agent, msg):
    # These values come from actual LangChain message objects, including provider raw output.
    kind = "tool_result" if isinstance(msg, ToolMessage) else (
        "tool_request" if isinstance(msg, AIMessage) and msg.tool_calls else "response" if isinstance(msg, AIMessage) else "prompt")
    record = {"event": "message", "agent": agent, "class": type(msg).__name__, "kind": kind,
              "content": msg.content, "tool_calls": getattr(msg, "tool_calls", []),
              "invalid_tool_calls": getattr(msg, "invalid_tool_calls", []),
              "tool_call_id": getattr(msg, "tool_call_id", None), "tool_name": getattr(msg, "name", None),
              "tool_status": getattr(msg, "status", None),
              "metadata": getattr(msg, "response_metadata", {}), "usage": getattr(msg, "usage_metadata", None)}
    record = json.loads(redact(record))
    print(json.dumps(record, ensure_ascii=False), flush=True)
    return record


def gemini_factory(settings):
    if not os.getenv("GOOGLE_API_KEY"):
        raise ExecutionError("Set GOOGLE_API_KEY in your local .env before analyzing. No API key was found.")
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=settings.model, api_key=os.environ["GOOGLE_API_KEY"],
                                 vertexai=False, temperature=0, max_retries=0,
                                 timeout=settings.timeout, max_output_tokens=settings.max_output_tokens)


def structured_model(model, schema):
    if schema is Research and getattr(model, "model", None) in {"gemini-3.8-flash", "models/gemini-3.8-flash"}:
        from langchain_google_genai import ChatGoogleGenerativeAI
        if isinstance(model, ChatGoogleGenerativeAI):
            # Native structured output binds the model before parsing, so set effort on that copy.
            return model.model_copy(update={"reasoning_effort": "low"})
    return model


def diagnostic_error(record, exc, category=None):
    status, category, explanation = error_details(exc, category)
    record.update(http_status=status if status is not None else record.get("http_status"), exception_type=type(exc).__name__,
                  error_category=category, error=explanation)


def local_diagnostic(settings, session_id, operation, exc, category, *, agent=None, remaining=None):
    record = {"event": "local_diagnostic", "session_id": redact_text(session_id), "agent": agent,
              "operation": operation, "observed_at": utc_timestamp(), "model": redact_text(settings.model),
              "provider_status": "not_invoked", "remaining_requests": remaining}
    diagnostic_error(record, exc, category)
    return record


class AgentRuntime:
    def __init__(self, name, state, settings, factory=gemini_factory):
        self.name, self.state, self.settings, self.factory = name, state, settings, factory
        self.messages, self.trace = [], []
        self.calls = self.tool_calls = self.successes = 0
        self.started = time.perf_counter()

    def log(self, msg):
        self.messages.append(msg)
        record = inspect_message(self.name, msg)
        self.trace.append(record)
        if record["kind"] in {"tool_request", "tool_result"}:
            self.emit_activity(record["kind"], **{k: record[k] for k in (
                "tool_calls", "tool_call_id", "tool_name", "tool_status")})

    def emit_activity(self, kind, **details):
        from langgraph.config import get_stream_writer
        try:
            writer = get_stream_writer()
        except RuntimeError:
            return  # Direct agent unit tests have no graph stream.
        writer({"event": "agent_activity", "agent": self.name, "kind": kind, **details})

    def local_failure(self, operation, exc, category):
        self.trace.append(local_diagnostic(self.settings, self.state.session_id, operation, exc, category,
                                           agent=self.name, remaining=self.settings.max_requests - self.state.model_calls - self.calls))

    def invoke(self, runnable, messages, phase, *, operation=None, schema=None):
        operation = operation or phase
        request_number = self.state.model_calls + self.calls + 1
        if request_number > self.settings.max_requests:
            error = ExecutionError("Configured Gemini request limit reached. No further requests were made.")
            self.local_failure(operation, error, "request_budget")
            raise error
        self.calls += 1  # Count attempts, including failures.
        record = {"event": "request_diagnostic", "session_id": redact_text(self.state.session_id),
                  "agent": self.name, "request_number": request_number, "phase": phase, "operation": operation,
                  "schema": schema.__name__ if schema else None, "model": redact_text(self.settings.model),
                  "timeout_seconds": self.settings.timeout, "remaining_requests": self.settings.max_requests - request_number,
                  "provider_status": "failed", "validation_status": "not_run" if schema else "not_applicable",
                  "http_status": None, "exception_type": None, "error_category": None, "error": None,
                  "token_usage": None, "checks": {}, "started_at": utc_timestamp()}
        started = time.perf_counter()
        try:
            try:
                result = runnable.invoke(messages)
            finally:
                record["duration_seconds"] = time.perf_counter() - started
                record["ended_at"] = utc_timestamp()
        except Exception as exc:
            diagnostic_error(record, exc)
            self.trace.append({"event": "request_error", "agent": self.name, "phase": phase,
                               "exception_type": record["exception_type"], "http_status": record["http_status"],
                               "error": record["error"]})
            raise
        else:
            record["provider_status"] = "success"
        finally:
            self.trace.append(record)
        raw = result.get("raw") if schema and isinstance(result, dict) else result
        record["token_usage"] = token_usage(raw)
        metadata = getattr(raw, "response_metadata", None) or {}
        record["http_status"] = next((value for value in (metadata.get("http_status"), metadata.get("status_code"))
                                      if type(value) is int and 100 <= value <= 599), None)
        if not schema:
            return result
        if raw is not None and isinstance(result, dict):
            self.log(raw)
        if not isinstance(result, dict) or result.get("parsing_error") or result.get("parsed") is None:
            error = ExecutionError("Invalid structured output; stopped without using an unvalidated routing decision.")
            parsing_error = result.get("parsing_error") if isinstance(result, dict) else None
            parsing_error = parsing_error if isinstance(parsing_error, Exception) else error
            invalid = isinstance(parsing_error, ValidationError) or isinstance(parsing_error.__cause__, ValidationError)
            record["validation_status"] = "validation_failed" if invalid else "parsing_failed"
            diagnostic_error(record, parsing_error, "validation" if invalid else "structured_output")
            raise error
        try:
            parsed = schema.model_validate(result["parsed"])
        except ValidationError as exc:
            record["validation_status"] = "validation_failed"
            diagnostic_error(record, exc, "validation")
            raise
        record["validation_status"] = "passed"
        return parsed

    def record_check(self, schema, check, passed):
        record = next((event for event in reversed(self.trace) if event["event"] == "request_diagnostic"
                       and event["schema"] == schema.__name__), None)
        if record is not None:
            record["checks"][check] = "passed" if passed else "rejected"

    def run(self, schema, prompt, payload, tools=(), tool_phase=False, force_tool=None, *,
            operation="structured_output", tool_operation="tool_request"):
        messages = [SystemMessage(content=prompt), HumanMessage(content=json.dumps(payload, default=str, ensure_ascii=False))]
        for message in messages:
            self.log(message)
        try:
            model = self.factory(self.settings)
        except Exception as exc:
            category = "missing_api_key" if self.factory is gemini_factory and not os.getenv("GOOGLE_API_KEY") else "local_setup"
            self.local_failure(tool_operation if tool_phase else operation, exc, category)
            raise
        if tool_phase:
            kwargs = {"tool_choice": force_tool} if force_tool else {}
            try:
                runnable = model.bind_tools(list(tools), **kwargs)
            except Exception as exc:
                self.local_failure(tool_operation, exc, "local_setup")
                raise
            response = self.invoke(runnable, messages, "tool_request", operation=tool_operation)
            if not isinstance(response, AIMessage):
                raise ExecutionError("Provider did not return an AIMessage")
            self.log(response); messages.append(response)
            available = {t.name: t for t in tools}
            for call in response.tool_calls:
                self.tool_calls += 1
                try:
                    if self.tool_calls > self.settings.max_tool_calls:
                        raise ExecutionError("Tool call budget exceeded")
                    if call["name"] not in available:
                        raise ExecutionError("Unknown tool")
                    result = available[call["name"]].invoke(call["args"])
                    ok = not (isinstance(result, dict) and "error" in result)
                    self.successes += int(ok)
                    status = "success" if ok else "error"
                except Exception as exc:
                    result, status = {"error": safe_error(exc)}, "error"
                    if call["name"] == force_tool and not isinstance(exc, ExecutionError):
                        self.local_failure("local_research_retrieval", exc, "research_index")
                tool_message = ToolMessage(content=json.dumps(result, ensure_ascii=False, default=str),
                                           tool_call_id=call["id"], name=call["name"], status=status)
                self.log(tool_message); messages.append(tool_message)
            if force_tool and not any(c["name"] == force_tool for c in response.tool_calls):
                raise ExecutionError("Required provider tool call was absent; cannot claim genuine retrieval")
        # Separate call avoids unsupported simultaneous function calling and native structured output.
        try:
            runnable = structured_model(model, schema).with_structured_output(schema, method="json_schema", include_raw=True)
        except Exception as exc:
            self.local_failure(operation, exc, "local_setup")
            raise
        parsed = self.invoke(runnable, messages, "structured_output", operation=operation, schema=schema)
        self.trace.append({"event": "structured_output", "agent": self.name, "schema": schema.__name__,
                           "validated": True, "value": parsed.model_dump()})
        return parsed

    def updates(self):
        return {"messages": self.messages, "agent_trace": self.trace,
                "model_calls": self.state.model_calls + self.calls,
                "tool_calls": self.state.tool_calls + self.tool_calls,
                "tool_successes": self.state.tool_successes + self.successes,
                "elapsed_seconds": self.state.elapsed_seconds + time.perf_counter() - self.started}
