# Config

## Environment Variables

- `ANTHROPIC_API_KEY` **required** — backend/app/config.py
- `CORS_ORIGINS` (has default) — backend/.env.example
- `DATABASE_URL` (has default) — backend/.env.example
- `DEBUG` (has default) — backend/.env.example
- `DEFAULT_MODEL` **required** — backend/app/config.py
- `EXA_API_KEY` **required** — backend/app/config.py
- `FMP_API_KEY` (has default) — backend/.env
- `FRED_API_KEY` **required** — backend/app/config.py
- `GOOGLE_API_KEY` **required** — backend/app/config.py
- `GROQ_API_KEY` **required** — backend/app/config.py
- `HOME` (has default) — backend/app/lib/agent/code_execution.py
- `KALSHI_API_KEY_ID` **required** — backend/app/config.py
- `KALSHI_PRIVATE_KEY_PEM` **required** — backend/app/config.py
- `LANG` (has default) — backend/app/lib/agent/code_execution.py
- `LLM_CONNECTION_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `LLM_OVERALL_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `LLM_RETRY_BACKOFF_SECONDS` **required** — backend/app/config.py
- `LLM_RETRY_COUNT` **required** — backend/app/config.py
- `LLM_RETRY_MAX_BACKOFF_SECONDS` **required** — backend/app/config.py
- `LLM_STREAM_IDLE_TIMEOUT_SECONDS` **required** — backend/app/config.py
- `NIRVANA_LOGS_DIR` **required** — backend/app/lib/agent/turn_logger.py
- `NIRVANA_MARKET_INTERNALS` (has default) — backend/app/config.py
- `NIRVANA_RESULTS_DIR` **required** — backend/app/lib/agent/result_store.py
- `NOW_WHAT_PROJECT` (has default) — scripts/now_what.py
- `OPENAI_API_KEY` **required** — backend/app/config.py
- `OPENBB_API_KEY` **required** — backend/.env.example
- `OPENROUTER_API_KEY` **required** — backend/app/config.py
- `PATH` (has default) — backend/app/lib/agent/code_execution.py
- `SECRET_KEY` (has default) — backend/.env.example
- `SINGLE_USER_MODE` (has default) — backend/app/config.py

## Config Files

- `backend/.env.example`
- `docker-compose.yml`
- `frontend/tailwind.config.js`
- `frontend/vite.config.js`
