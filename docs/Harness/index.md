# Agentic Harness - Investment Research Platform

Last Updated: 2026-08-15

This wiki captures the agentic harness design primitives for a vendor-agnostic investment research platform supporting market tracking, analytics/backtesting, and dashboard state updates (watchlists, portfolio, markets, analytics).

## LiteLLM timeout and retry policy

All streamed and non-streamed LiteLLM calls disable library-level retries and use application settings resolved through env → `~/.nirvana/config.json` → default:

| Environment variable | Config key | Default |
|---|---|---:|
| `LLM_CONNECTION_TIMEOUT_SECONDS` | `llm_connection_timeout_seconds` | 10 seconds |
| `LLM_OVERALL_TIMEOUT_SECONDS` | `llm_overall_timeout_seconds` | 120 seconds |
| `LLM_RETRY_COUNT` | `llm_retry_count` | 2 retries |
| `LLM_RETRY_BACKOFF_SECONDS` | `llm_retry_backoff_seconds` | 0.5 seconds |
| `LLM_RETRY_MAX_BACKOFF_SECONDS` | `llm_retry_max_backoff_seconds` | 10 seconds |

The connection timeout bounds stream acquisition and time to first chunk. The overall timeout bounds each complete provider attempt. Retry count, capped backoff, and the named `llm` circuit in `BreakerBox` bound total latency and spend. Provider `Retry-After` takes precedence up to the configured backoff cap; other retries use bounded exponential backoff with jitter.

| Failure class | Before response data | After text or tool-call data |
|---|---|---|
| rate limit | retry | typed `incomplete`; never restart |
| timeout | retry | typed `incomplete`; never restart |
| connection | retry | typed `incomplete`; never restart |
| provider 5xx | retry | typed `incomplete`; never restart |
| context overflow | compact and use its bounded retry | typed `incomplete`; never restart |
| authentication/configuration, including invalid request and permission | fail | fail; never restart |
| malformed response, schema failure, or content filter | fail | typed `incomplete`; never restart |
| cancellation | re-raise | re-raise; never restart |

Attempt telemetry records only attempt number, failure class, bounded backoff, whether response data started, outcome, and (on failure) the secret-free exception class name and HTTP status code. It does not record exception payloads, request bodies, or credentials.

## Concepts
- [Design Primitives](concepts/design-primitives.md)
- [Context Lifecycle](concepts/context-lifecycle.md)

## Entities
- [Tool System](entities/tool-system.md)
- [Command System](entities/command-system.md)
- [Agent System](entities/agent-system.md)
- [Permission System](entities/permission-system.md)
- [Compaction System](entities/compaction-system.md)
- [Skill System](entities/skill-system.md)
- [Memory System](entities/memory-system.md)
- [State Management](entities/state-management.md)
- [Dashboard State System](entities/dashboard-state-system.md)

## Change Log
- [log.md](log.md)
