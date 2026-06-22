# Code Style Guide

Coding conventions and style guidelines for the Nirvana project. Read the
[engineering principles charter](./engineering-principles.md) first — this guide
assumes it.

## General Principles

- **Consistency** - Follow established patterns in the codebase
- **Clarity** - Write self-documenting code with meaningful names
- **Simplicity** - Prefer simple, readable solutions over clever ones
- **Testing** - Write tests for new functionality

## Backend (Python/FastAPI)

### Code Style
- Follow **PEP 8** style guidelines
- Use **`ruff format`** for code formatting (the PostToolUse save-hook runs it;
  no `ruff check --fix` on save)
- Use **type hints** for all function parameters and return values
- Maximum line length: **88 characters** (`ruff` default)

### Naming Conventions
```python
# Variables and functions: snake_case
user_email = "user@example.com"
def get_user_by_id(user_id: int) -> User:

# Classes: PascalCase  
class UserService:
class WatchlistItem:

# Constants: UPPER_SNAKE_CASE
MAX_WATCHLIST_ITEMS = 50
DEFAULT_TIMEOUT = 30
```

### File Organization
```
app/
├── models/          # SQLAlchemy models
├── routes/          # FastAPI route handlers
├── lib/            # Business logic and utilities
├── dependencies.py  # FastAPI dependencies
└── main.py         # Application entry point
```

### Error Handling
```python
# Use HTTPException for API errors
from fastapi import HTTPException

if not user:
    raise HTTPException(status_code=404, detail="User not found")

# Use proper logging
import logging
logger = logging.getLogger(__name__)

try:
    result = risky_operation()
except Exception as e:
    logger.error(f"Operation failed: {e}")
    raise HTTPException(status_code=500, detail="Internal server error")
```

## Frontend (React/JavaScript)

### Code Style
- Use **ESLint** with `--fix` for formatting + linting (the PostToolUse
  save-hook runs `eslint --fix`)
- Prefer **functional components** with hooks
- Write **plain JSX** (`.jsx`) — the frontend is JavaScript, not typed
- Use the `@/` path alias for `frontend/src/` imports (see `vite.config.js`)

### Naming Conventions
```javascript
// Components: PascalCase
const UserProfile = () => {}
const WatchlistItem = () => {}

// Variables and functions: camelCase
const userName = "john_doe"
const getUserData = async () => {}

// Constants: UPPER_SNAKE_CASE
const MAX_RETRY_ATTEMPTS = 3
const API_BASE_URL = "http://localhost:6900"  // single-user backend port

// Files: kebab-case
user-profile.jsx
watchlist-item.jsx
```

### Component Structure
```javascript
// Imports first
import React, { useState, useEffect } from 'react'
import { Button } from '@/components/ui/button'

// Component definition
const ComponentName = ({ prop1, prop2 }) => {
  // Hooks at the top
  const [state, setState] = useState(null)
  
  // Event handlers
  const handleClick = () => {
    // Implementation
  }
  
  // Effects
  useEffect(() => {
    // Side effects
  }, [])
  
  // Render
  return (
    <div>
      {/* JSX content */}
    </div>
  )
}

export default ComponentName
```

### State Management
- Use **Zustand** for global state
- Use **useState** for local component state
- Keep state as close to where it's used as possible

## Database (SQLite-first dual-mode)

The app runs on **SQLite by default** (single-user, `~/.nirvana/nirvana.db`,
auto-created) and on Postgres in cloud mode. Code paths must work in both —
gate SQLite-only logic on `settings.is_sqlite` (`app/config.py:47`). See
charter principle 1.

### Schema Design
- Use **snake_case** for table and column names
- Include `created_at` and `updated_at` timestamps
- Use foreign key constraints with CASCADE deletes
- Add appropriate indexes for query performance

### Migration Guidelines
Migrations apply to **cloud (Postgres) mode only** — SQLite single-user mode
auto-creates tables and runs no migrations.
```python
# Cloud mode only. Always use descriptive migration messages.
alembic revision --autogenerate -m "add_user_preferences_table"

# Include both upgrade and downgrade operations
def upgrade():
    # Forward migration
    pass

def downgrade():
    # Reverse migration  
    pass
```

## Testing

### Backend Tests
```python
# Use pytest for testing (venv `pytest`, SQLite). Test files: test_*.py,
# test functions: test_*. Mutations run through the permission pipeline and
# record a StateLog entry (charter principle 4) — assert on both.

def test_add_to_watchlist_records_state_log(db_session, watchlist):
    # Arrange / Act
    result = add_to_watchlist(db_session, watchlist.id, symbol="AAPL")

    # Assert the mutation + its audit trail
    assert result.symbol == "AAPL"
    log = db_session.query(StateLog).order_by(StateLog.id.desc()).first()
    assert log.action == "add_to_watchlist"
```

### Frontend Tests
```javascript
// Use React Testing Library
// Test files: *.test.jsx

import { render, screen } from '@testing-library/react'
import UserProfile from './UserProfile'

test('renders user profile', () => {
  render(<UserProfile user={mockUser} />)
  expect(screen.getByText('User Profile')).toBeInTheDocument()
})
```

## Documentation

### Code Comments
```python
# Use docstrings for functions and classes. Market data comes from
# yfinance / SEC EDGAR and is wrapped once in lib/market_data.py — callers
# consume the envelope (see charter principle 3).
def get_quote(symbol: str) -> dict:
    """
    Fetch a current stock quote via the market-data orchestrator.

    Args:
        symbol: Stock ticker symbol (e.g., 'AAPL')

    Returns:
        A market-data envelope (data + source + ttl), already wrapped by
        ``lib/market_data.py``. Never call ``wrap_market_result`` yourself.

    Raises:
        HTTPException: If symbol not found or the provider errors.
    """
```

### README Updates
- Update relevant README files when adding features
- Include setup instructions for new dependencies
- Document environment variables and configuration

## Git Workflow

### Commit Messages
```bash
# Format: type(scope): description
feat(auth): add session-based authentication
fix(api): handle missing stock symbol error
docs(readme): update installation instructions
refactor(db): optimize watchlist queries
```

### Branch Naming
```bash
# Feature branches
feature/user-authentication
feature/stock-charts

# Bug fixes  
fix/login-redirect-issue
fix/price-update-bug

# Documentation
docs/api-reference
docs/setup-guide
```
