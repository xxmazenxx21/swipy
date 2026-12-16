# Swipe Backend

Backend for Swipe: FastAPI + PostgreSQL 16 (async SQLAlchemy 2.0, Alembic), Python 3.12, managed with `uv`.

**Current state:** foundation plus authentication. Existing modules: `health`, `users`, `auth` (see section 8). Everything in sections 1–6 is business context, not a description of existing code. Do not build a domain module or entity until explicitly asked; they are added one at a time.

## 1. Project overview

Swipe is a Tinder-style discovery platform for Egyptian local clothing brands. Categories: clothes, accessories, shoes. Audience: men and women.

It is built from 3 products:

**A. Swipe Discovery** (mobile app for buyers)
- Items are shown one by one:
  - Swipe left = Skip.
  - Swipe right = Like, then a bottom sheet: add to cart or save to likes.
  - Swipe up = add to cart directly. Size/color must be chosen first.
- An Undo button returns to the previous item.
- Onboarding collects gender (men/women), sizes, style and budget to solve cold start.
- Recommendations start rule-based (likes, skips, categories, prices) and move to ML later.

**B. Brand Dashboard**
- Open registration, no prior approval.
- Brands upload products with variants (size × color), with stock tracked per variant. Bulk upload via CSV/Excel.
- Brands manage orders, set their return policy and choose a shipping method.

**C. Store Builder** (Shopify-like brand sites built from our themes)
- **Out of MVP (Phase 3).**
- Key future requirement: catalog and inventory are shared between the marketplace and the brand's own site (single source of stock).

## 2. Actors

- **Buyer (User):** discovers, likes/skips, cart, checkout, tracks orders, reviews.
- **Brand (Vendor):** self-registers, manages products/inventory/orders, picks a shipping method, responsible for its own returns.
- **Admin (us):** monitors brands/products/orders, can suspend any brand or product, manages the contracted shipping company.
- **External systems:** shipping company API (Bosta/Mylerz, not decided yet), payment gateway (Paymob/Fawry), image CDN, Redis (planned for the swipe feed cache).

## 3. Business rules already decided

- **Multi-vendor cart:** one checkout, one payment, then the Order is split into one **SubOrder per brand**.
- **Hybrid shipping:** each brand chooses to ship itself OR via the platform's shipping company. **Each SubOrder must know its shipping method.**
- **Shipping fees:** if several brands in one cart ship via the platform, the buyer pays shipping **once**. Self-shipping brands are charged separately, so the buyer may receive multiple shipments.
- **Order status flow:** new → preparing → shipped → delivered → returned.
- **Returns** are each brand's responsibility. The platform only displays the brand's return policy on the product page and at checkout; return requests go to the brand.
- **Order refused at delivery:** the brand bears the cost.
- **MVP goal:** a real production launch, not a demo.

## 4. Planned domain entities (NOT implemented unless marked, do not create until asked)

- **Users:** User (built), Preferences, Swipe, Like, Follow
- **Catalog:** Brand, ReturnPolicy, Product, Variant, Inventory, Category
- **Orders:** Cart, Order, SubOrder, Payment, Shipment, ShippingMethod, Return

Design notes:
- The Swipe table will grow very fast (hundreds of swipes per user per day). Think about indexing, partitioning and archiving when it is built.
- Undo requires keeping the last shown items per user session.

## 5. Phases

- **MVP:** mobile swipe + undo + cart + likes + checkout + order tracking, brand dashboard, hybrid shipping with one carrier, admin panel.
- **Phase 2:** brand analytics (impressions, likes, skips, conversion), smarter recommendations, notifications, coupons, follow brands.
- **Phase 3:** Store Builder + subdomains.
- **Phase 4:** custom domains, ML recommendations, brand app.

## 6. Open questions (do NOT assume answers, ask)

If a task depends on one of these, stop and ask. When one is answered, move it to section 3.

- Which shipping company?
- How is shipping displayed when a cart mixes self-shipping and platform-shipping brands?
- Undo depth: one item or several?
- Minimum brand registration data?
- Mandatory image standards?
- Do products need review before appearing in the swipe?
- Coverage: all of Egypt or specific governorates?
- Allowed preparation time?
- Can buyers inspect before accepting?
- Launch date and number of launch brands?

## 7. Architecture and conventions

### Layout

```
app/
  main.py          FastAPI app and lifespan
  api.py           registers every module router under /api/v1
  core/            config.py (settings), database.py (engine, get_db, Base)
  common/          shared code, e.g. models.py (UUIDMixin, TimestampMixin)
  modules/<name>/  one folder per domain
alembic/           migrations (async env.py)
scripts/           CLI scripts, run with `uv run python -m scripts.<name>`
tests/             pytest, against a separate `swipe_test` database
```

### Modules

Module-based, like NestJS. Every domain lives in `app/modules/<name>/` with:

- `router.py`: like a controller. Thin, HTTP only.
- `schemas.py`: Pydantic request/response DTOs.
- `models.py`: SQLAlchemy models.
- `service.py`: business logic.
- `dependencies.py`: optional, module-specific `Depends`.

A module only has the files it needs: `health` has no DTOs or tables, `users` has no routes yet, and `auth` uses the `users` models.

### Adding a module

1. Create `app/modules/<name>/` with the files above.
2. Register its router in `app/api.py`.
3. Import its models in `alembic/env.py` so Alembic sees them.
4. Generate a migration, review it, then apply it.

### Rules

- **Async everywhere.** Get DB sessions through the `get_db` dependency. It does not commit; services commit explicitly.
- **Models** inherit the mixins plus `Base`: `class Thing(UUIDMixin, TimestampMixin, Base)`. Use `CreatedAtMixin` instead of `TimestampMixin` for rows that are never edited.
- **Errors:** services raise `HTTPException` directly, like Nest services throwing `ConflictException`.
- **Schema changes** always go through an Alembic migration. An autogenerated migration that is unexpectedly empty, or drops tables, usually means a model was not imported in `alembic/env.py`. Autogenerate never drops enum types, so add that to `downgrade()` by hand.
- **Config** comes only from `app/core/config.py`. Never hardcode secrets or read `os.environ` elsewhere. Add new variables to `.env.example` too.
- **Packages:** `uv` only (`uv add`, `uv run`), never pip.

## 8. Auth

### Roles

`Role` enum in `app/modules/users/models.py`: `user` (buyer), `brand`, `admin`. All account types share the `users` table. Signup accepts `user` and `brand` only. `phone` is required for both and nullable only for admins (enforced by a DB check).

### Token strategy

- **Access token:** JWT, 15 minutes, signed with `JWT_ACCESS_SECRET`. Not stored.
- **Refresh token:** JWT, 30 days, signed with `JWT_REFRESH_SECRET` (must be different). Each one has a `refresh_tokens` row, one active row per device/session, found by its `jti` claim. Only its SHA-256 hash is stored.
- **`type` claim:** always checked, so one kind can never be used as the other.
- **Rotation:** every refresh revokes the old row and issues a new pair.
- **Reuse detection:** presenting a revoked refresh token revokes ALL of that user's sessions and returns 401. Clients must therefore never send the same refresh token twice, including in parallel requests.
- **Revocation delay:** logout and reuse detection end refresh tokens only. An access token already issued works until it expires.
- **Suspension and role changes** apply immediately, because guards read `is_active` and `role` from the database, not from the token.

### NestJS → FastAPI

| NestJS | FastAPI (this project) |
|---|---|
| `JwtStrategy` + `@UseGuards(AtGuard)` | `Depends(get_current_user)` |
| `RtStrategy` + `RtGuard` | refresh token verification in `auth/service.py` |
| `@Roles()` + `RolesGuard` | `Depends(require_roles(Role.X))` |
| `@GetCurrentUser()` | `current_user: User = Depends(get_current_user)` |
| DTO + class-validator | Pydantic schema |
| Module / Controller / Service | `app/modules/<name>/` → `router.py` / `service.py` |

`require_roles` already includes `get_current_user` and returns the user, so a route needs only one of them.

### Creating an admin

Admins cannot sign up through the API:

```bash
uv run python -m scripts.create_admin --email admin@example.com --password '...'
```

Leave out `--password` to be prompted, which keeps it out of shell history. `--name` and `--phone` are optional.

### Not built yet

- Forgot password, reset password, and change password are not built yet. They will come later with OTP via an email or SMS provider (not chosen). Don't add them until asked.
- Brand-specific data (categories, products, prices, discount prices) will live in a future `brands` module linked one-to-one to a `users` row with role=brand. Not built yet.

## Commands

Run from the project root.

```bash
cp .env.example .env                                  # first time only, then fill in the JWT secrets
docker compose up -d --wait                           # start DB
docker compose down                                   # stop DB (data is kept)
uv sync                                               # install dependencies
uv run alembic upgrade head                           # run migrations
uv run alembic revision --autogenerate -m "message"   # create a migration
uv run uvicorn app.main:app --reload                  # run server on :8000
uv run pytest                                         # run tests (DB must be up)
curl http://localhost:8000/api/v1/health              # check API + DB
```

Only the DB runs in Docker; the API runs locally. Postgres uses host port **5433** by default because 5432 is used by other projects. A developer's `.env` may override it, so check `POSTGRES_PORT` there before connecting.
