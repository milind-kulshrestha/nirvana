# Routes

## CRUD Resources

- **``** GET | POST | GET/:id | PATCH/:id | DELETE/:id
- **`/conversations`** GET | POST | GET/:id | DELETE/:id → Conversation
- **`/{kind}`** POST | GET/:id | PUT/:id | DELETE/:id → {kind}
- **`/{kind}/{slug}/raw`** GET | POST | PUT/:id → Raw
- **`/{watchlist_id}/items`** GET | POST | GET/:id | DELETE/:id → Item

## Other Routes

- `GET` `/` params() ✓
- `GET` `/health` params()
- `GET` `/conditions` params() → in: Use ✓
- `GET` `/exec/{conv}/{name}` params(conv, name)
- `GET` `/research/{slug}/{name}` params(slug, name)
- `POST` `/register` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/login` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/logout` params() → in: RegisterRequest, out: UserResponse [auth]
- `GET` `/me` params() → in: Use, out: UserResponse [auth]
- `PUT` `/me` params() → in: UpdateUserRequest, out: UserResponse [auth]
- `POST` `/resolve` params() → in: ResolveRequest [auth]
- `GET` `/latest` params() → in: Sessio [auth, db]
- `POST` `/run` params() ✓
- `GET` `/outcomes` params() → in: Sessio [auth, db]
- `POST` `/outcomes/evaluate` params() [auth]
- `GET` `/events` params() → in: datetime [auth, db]
- `POST` `/refresh` params() → in: BackgroundTasks [cache]
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db]
- `POST` `/send` params() → in: Use [auth, cache] ✓
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db]
- `POST` `/actions/{action_id}/confirm/stream` params(action_id) → in: Use [auth, cache]
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth]
- `GET` `/actions/pending` params() [auth] ✓
- `GET` `/api/diagnostics/versions` params() ✓
- `GET` `/research/by-symbol/{symbol}` params(symbol) [auth]
- `POST` `/views/{slug}/run` params(slug) [auth]
- `GET` `/views/{slug}/run/{run_id}` params(slug, run_id) [auth]
- `POST` `/mark-all-read` params() → in: Sessio [auth, db]
- `GET` `/pulse` params() [auth, db, cache]
- `GET` `/insights` params() → in: Use [auth]
- `DELETE` `/conversations/{conv_id}/session-memory` params(conv_id) [auth, db]
- `DELETE` `/facts` params() [auth, db]
- `DELETE` `/facts/{fact_id}` params(fact_id) [auth, db]
- `POST` `/import` params() → in: UploadFile [auth, db, upload]
- `GET` `/positions` params() → in: Sessio [auth, db]
- `PATCH` `/accounts/{account_number}` params(account_number) [auth, db]
- `DELETE` `/positions` params() → in: Sessio [auth, db]
- `GET` `/snapshot` params() → in: boo [auth, cache]
- `GET` `/jobs` params() → in: Use
- `DELETE` `/jobs/{job_id}` params(job_id) [db]
- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
- `GET` `/api/settings` params() → in: Use ✓
- `PUT` `/api/settings` params() → in: UpdateSettingsRequest [db] ✓
- `GET` `/api/settings/models` params() → in: Use ✓
- `GET` `/api/settings/schedule-options` params() → in: Use ✓
- `GET` `/api/settings/status` params() → in: Use ✓
- `GET` `/api/settings/permissions` params() → in: Use ✓
- `PUT` `/api/settings/permissions` params() → in: UpdateSettingsRequest [db] ✓
- `POST` `/api/settings/reset-starters` params() → in: Use ✓
