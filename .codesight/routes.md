# Routes

## CRUD Resources

- **`/conversations`** GET | POST | GET/:id | DELETE/:id → Conversation
- **`/custom`** GET | POST | GET/:id | DELETE/:id → Custom
- **``** GET | POST | GET/:id | PUT/:id | DELETE/:id
- **`/{kind}`** POST | GET/:id | PUT/:id | DELETE/:id → {kind}
- **`/{kind}/{slug}/raw`** GET | POST | PUT/:id → Raw
- **`/{watchlist_id}/items`** GET | POST | GET/:id | DELETE/:id → Item

## Other Routes

- `GET` `/` params() [auth, db]
- `GET` `/health` params() [auth, db]
- `POST` `/register` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/login` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `POST` `/logout` params() → in: RegisterRequest, out: UserResponse [auth, db]
- `GET` `/me` params() → in: Use, out: UserResponse [auth, db]
- `PUT` `/me` params() → in: UpdateUserRequest, out: UserResponse [auth, db]
- `GET` `/conversations/{conversation_id}/messages` params(conversation_id) [auth, db, cache]
- `POST` `/send` params() → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/confirm` params(action_id) → in: Use [auth, db, cache]
- `POST` `/actions/{action_id}/reject` params(action_id) → in: Use [auth, db, cache]
- `GET` `/actions/pending` params() [auth, db, cache]
- `GET` `/snapshot` params() → in: Use [auth, db, cache]
- `POST` `/refresh` params() → in: Sessio [auth, db, cache]
- `GET` `/holdings/{symbol}` params(symbol) → in: Use [auth, db, cache]
- `DELETE` `/conversations/{conv_id}/session-memory` params(conv_id) [auth, db]
- `DELETE` `/facts` params() [auth, db]
- `DELETE` `/facts/{fact_id}` params(fact_id) [auth, db]
- `POST` `/import` params() → in: UploadFile [auth, db, upload]
- `GET` `/positions` params() → in: Sessio [auth, db, upload]
- `PATCH` `/accounts/{account_number}` params(account_number) [auth, db, upload]
- `DELETE` `/positions` params() → in: Sessio [auth, db, upload]
- `GET` `/api/securities/{symbol}` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/insider-trades` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/fundamentals` params(symbol) → out: SecurityResponse
- `GET` `/api/securities/{symbol}/earnings` params(symbol) → out: SecurityResponse
- `GET` `/api/settings` params() → in: Use [auth, db, ai] ✓
- `PUT` `/api/settings` params() → in: UpdateSettingsRequest [auth, db, ai] ✓
- `GET` `/api/settings/models` params() → in: Use [auth, db, ai] ✓
- `GET` `/api/settings/status` params() → in: Use [auth, db, ai] ✓
- `GET` `/api/settings/permissions` params() → in: Use [auth, db, ai] ✓
- `PUT` `/api/settings/permissions` params() → in: UpdateSettingsRequest [auth, db, ai] ✓
- `POST` `/api/settings/reset-starters` params() → in: Use [auth, db, ai] ✓
- `GET` `/system` params() → in: Use [auth, db]
- `POST` `/` params() → in: CreateSkillRequest [auth, db]
