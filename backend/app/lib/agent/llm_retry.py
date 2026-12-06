import asyncio
import logging
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import Enum
from typing import Any, AsyncGenerator, Awaitable, Callable

import litellm

from app.config import settings
from app.lib.agent.circuit_breaker import CircuitBreaker


class FailureClass(str, Enum):
    RATE_LIMIT = "rate-limit"
    TIMEOUT = "timeout"
    CONNECTION = "connection"
    PROVIDER_5XX = "5xx"
    AUTH_CONFIG = "auth/config"
    CONTEXT_OVERFLOW = "context-overflow"
    CANCELLATION = "cancellation"
    MALFORMED = "malformed"


RETRY_DECISIONS = {
    FailureClass.RATE_LIMIT: {False: True, True: False},
    FailureClass.TIMEOUT: {False: True, True: False},
    FailureClass.CONNECTION: {False: True, True: False},
    FailureClass.PROVIDER_5XX: {False: True, True: False},
    FailureClass.AUTH_CONFIG: {False: False, True: False},
    FailureClass.CONTEXT_OVERFLOW: {False: True, True: False},
    FailureClass.CANCELLATION: {False: False, True: False},
    FailureClass.MALFORMED: {False: False, True: False},
}


def _litellm_types(*names: str) -> tuple[type[BaseException], ...]:
    return tuple(
        error_type
        for name in names
        if isinstance((error_type := getattr(litellm, name, None)), type)
    )


def classify_failure(error: BaseException) -> FailureClass:
    if isinstance(error, asyncio.CancelledError):
        return FailureClass.CANCELLATION
    if isinstance(error, _litellm_types("ContextWindowExceededError")):
        return FailureClass.CONTEXT_OVERFLOW
    if isinstance(error, _litellm_types("RateLimitError", "RouterRateLimitError")):
        return FailureClass.RATE_LIMIT
    if isinstance(error, (TimeoutError, *_litellm_types("Timeout"))):
        return FailureClass.TIMEOUT
    if isinstance(error, (ConnectionError, *_litellm_types("APIConnectionError"))):
        return FailureClass.CONNECTION
    if isinstance(
        error,
        _litellm_types(
            "InternalServerError",
            "ServiceUnavailableError",
            "BadGatewayError",
        ),
    ):
        return FailureClass.PROVIDER_5XX
    if isinstance(
        error,
        _litellm_types(
            "AuthenticationError",
            "BadRequestError",
            "InvalidRequestError",
            "PermissionDeniedError",
            "NotFoundError",
            "UnprocessableEntityError",
            "UnsupportedParamsError",
            "BudgetExceededError",
        ),
    ):
        return FailureClass.AUTH_CONFIG
    if isinstance(
        error,
        _litellm_types(
            "APIResponseValidationError",
            "JSONSchemaValidationError",
            "ContentPolicyViolationError",
            "ErrorEventError",
        ),
    ):
        return FailureClass.MALFORMED

    status_code = getattr(error, "status_code", None)
    if status_code == 429:
        return FailureClass.RATE_LIMIT
    if status_code == 408:
        return FailureClass.TIMEOUT
    if isinstance(status_code, int) and status_code >= 500:
        return FailureClass.PROVIDER_5XX
    if status_code in {400, 401, 403, 404, 422}:
        return FailureClass.AUTH_CONFIG
    return FailureClass.MALFORMED


_PROVIDER_NAMES = {
    "openrouter": "OpenRouter",
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "gemini": "Google",
    "groq": "Groq",
    "zai": "Z.AI",
}


def user_message(
    failure_class: FailureClass, error: BaseException | None, model: str
) -> tuple[str, str | None]:
    """Plain-language text + next step for a failed model call (C190).

    Returns ``(message, action)``; ``action == "settings"`` means the fix is in
    Settings -> API Keys, so the UI can link there.
    """
    provider = _PROVIDER_NAMES.get(model.split("/", 1)[0], "the model provider")
    status = getattr(error, "status_code", None)
    name = type(error).__name__ if error is not None else ""
    if failure_class == FailureClass.AUTH_CONFIG:
        if status in (401, 403) or name in ("AuthenticationError", "PermissionDeniedError"):
            return (
                f"Your {provider} API key was rejected. Update it in "
                "Settings -> API Keys, then try again.",
                "settings",
            )
        if status == 402 or name == "BudgetExceededError":
            return (
                f"Your {provider} account is out of credit. Add credit, or switch "
                "to a key with credit in Settings -> API Keys.",
                "settings",
            )
        if status == 404 or name == "NotFoundError":
            return (
                f"The model {model} isn't available on {provider}. Pick another "
                "model and try again.",
                None,
            )
        return (f"{provider} rejected the request ({status or name}).", None)
    if failure_class == FailureClass.RATE_LIMIT:
        return (f"{provider} is rate-limiting requests. Wait a minute and try again.", None)
    if failure_class == FailureClass.PROVIDER_5XX:
        return (f"{provider} is having problems right now. Try again shortly.", None)
    if failure_class == FailureClass.TIMEOUT:
        return ("The model stopped responding (timeout).", None)
    if failure_class == FailureClass.CONTEXT_OVERFLOW:
        return ("This conversation got too long for the model. Start a new chat.", None)
    return (f"The model call failed ({failure_class.value}).", None)


def should_retry(failure_class: FailureClass, *, data_started: bool) -> bool:
    return RETRY_DECISIONS[failure_class][data_started]


def retry_after_seconds(
    error: BaseException, *, now: datetime | None = None
) -> float | None:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", None)
    if not headers:
        return None
    value = headers.get("retry-after") or headers.get("Retry-After")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        try:
            retry_at = parsedate_to_datetime(str(value))
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            current = now or datetime.now(timezone.utc)
            return max(0.0, (retry_at - current).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def retry_backoff_seconds(error: BaseException, *, attempt: int) -> float:
    retry_after = retry_after_seconds(error)
    maximum = settings.LLM_RETRY_MAX_BACKOFF_SECONDS
    if retry_after is not None:
        return min(retry_after, maximum)
    base = settings.LLM_RETRY_BACKOFF_SECONDS * (2 ** max(0, attempt - 1))
    return min(maximum, base + random.uniform(0.0, base * 0.25))


def log_attempt(
    logger: logging.Logger,
    *,
    attempt: int,
    failure_class: FailureClass | None,
    backoff_seconds: float | None,
    data_started: bool,
    outcome: str,
    turn_log: Any | None = None,
) -> None:
    fields = {
        "attempt": attempt,
        "failure_class": failure_class.value if failure_class else None,
        "backoff_seconds": backoff_seconds,
        "data_started": data_started,
        "outcome": outcome,
    }
    logger.info(
        "LLM attempt=%d class=%s backoff=%s data_started=%s outcome=%s",
        fields["attempt"],
        fields["failure_class"],
        fields["backoff_seconds"],
        fields["data_started"],
        fields["outcome"],
    )
    if turn_log is not None:
        turn_log.log_context_event("llm_attempt", **fields)


async def wait_before_retry(
    error: BaseException,
    *,
    attempt: int,
    failure_class: FailureClass,
    logger: logging.Logger,
    turn_log: Any | None = None,
) -> float:
    delay = retry_backoff_seconds(error, attempt=attempt)
    log_attempt(
        logger,
        attempt=attempt,
        failure_class=failure_class,
        backoff_seconds=delay,
        data_started=False,
        outcome="retrying",
        turn_log=turn_log,
    )
    await asyncio.sleep(delay)
    return delay


async def stream_chunks_with_timeouts(
    completion: Callable[..., Awaitable[Any]], kwargs: dict[str, Any]
) -> AsyncGenerator[Any, None]:
    response_stream = None
    connection_timeout = min(
        settings.LLM_CONNECTION_TIMEOUT_SECONDS,
        settings.LLM_OVERALL_TIMEOUT_SECONDS,
    )
    try:
        async with asyncio.timeout(settings.LLM_OVERALL_TIMEOUT_SECONDS):
            response_stream = await asyncio.wait_for(
                completion(**kwargs), timeout=connection_timeout
            )
            iterator = response_stream.__aiter__()
            try:
                first_chunk = await asyncio.wait_for(
                    iterator.__anext__(), timeout=connection_timeout
                )
            except StopAsyncIteration:
                return
            yield first_chunk
            idle_timeout = settings.LLM_STREAM_IDLE_TIMEOUT_SECONDS
            while True:
                try:
                    chunk = await asyncio.wait_for(
                        iterator.__anext__(), timeout=idle_timeout
                    )
                except StopAsyncIteration:
                    return
                yield chunk
    except BaseException:
        if response_stream is not None:
            close = getattr(response_stream, "aclose", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    pass
        raise


async def nonstream_completion_with_retry(
    completion: Callable[..., Awaitable[Any]],
    kwargs: dict[str, Any],
    *,
    logger: logging.Logger,
    operation: str,
    breaker: CircuitBreaker | None = None,
) -> Any:
    call_kwargs = dict(kwargs)
    call_kwargs["timeout"] = settings.LLM_OVERALL_TIMEOUT_SECONDS
    call_kwargs["num_retries"] = 0
    # #252/#240: the breaker MUST be shared across the calls in a turn so
    # cumulative cross-call failures trip the circuit and bound turn spend
    # (C117 burned $6.0967 over 20 calls with no cumulative bound). Callers in
    # a turn thread the turn-scoped ``llm`` breaker; a fresh per-call breaker
    # is only the standalone fallback for callers with no turn context.
    if breaker is None:
        breaker = CircuitBreaker()

    for attempt in range(1, settings.LLM_RETRY_COUNT + 2):
        try:
            async with asyncio.timeout(settings.LLM_OVERALL_TIMEOUT_SECONDS):
                response = await completion(**call_kwargs)
        except asyncio.CancelledError:
            log_attempt(
                logger,
                attempt=attempt,
                failure_class=FailureClass.CANCELLATION,
                backoff_seconds=None,
                data_started=False,
                outcome=f"{operation}:cancelled",
            )
            raise
        except Exception as error:
            failure_class = classify_failure(error)
            breaker.record_failure()
            can_retry = (
                should_retry(failure_class, data_started=False)
                and attempt <= settings.LLM_RETRY_COUNT
                and not breaker.should_stop()
            )
            if can_retry:
                await wait_before_retry(
                    error,
                    attempt=attempt,
                    failure_class=failure_class,
                    logger=logger,
                )
                continue
            log_attempt(
                logger,
                attempt=attempt,
                failure_class=failure_class,
                backoff_seconds=None,
                data_started=False,
                outcome=f"{operation}:failed",
            )
            raise
        breaker.record_success()
        log_attempt(
            logger,
            attempt=attempt,
            failure_class=None,
            backoff_seconds=None,
            data_started=True,
            outcome=f"{operation}:success",
        )
        return response

    raise RuntimeError("unreachable LLM retry state")
