# Swipe Backend

Backend for Swipe: FastAPI + PostgreSQL 16 (async SQLAlchemy 2.0, Alembic), Python 3.12, managed with `uv`.

**Current state:** foundation, authentication (section 8) and the catalog (section 9). Modules with endpoints: `health`, `auth`, `brands`, `categories`, `products`, `admin`. Models only: `users`. Everything in sections 1–6 is business context, not a description of existing code. Do not build a domain module or entity until explicitly asked; they are added one at a time.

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

- **Brand onboarding** happens in two steps, on two clients:
  1. The brand creates its account (role=brand) from the **mobile app** via `POST /auth/signup`, same as buyers. This creates only the `users` row.
  2. The brand logs in to the **web Brand Dashboard** and completes its brand profile. This creates the `brands` row.
- **Brand profile fields:**
  - Required: `name`, `address`.
  - Optional: `logo_url`, `description`, `latitude`/`longitude` (both or neither), `return_policy`, `shipping_method` (default `platform`).
- **Brand names are unique** (case-insensitive), first come first served. Disputes over a taken name are handled manually by the admin.
- **No profile, no catalog:** until the brand profile exists, the brand cannot create categories or products.
- **Catalog management:** products and categories are managed only from the web dashboard, never from the mobile app.
- **Multi-vendor cart:** one checkout, one payment, then the Order is split into one **SubOrder per brand**.
- **Hybrid shipping:** each brand chooses to ship itself OR via the platform's shipping company. **Each SubOrder must know its shipping method.**
- **Shipping fees:** if several brands in one cart ship via the platform, the buyer pays shipping **once**. Self-shipping brands are charged separately, so the buyer may receive multiple shipments.
- **Order status flow:** new → preparing → shipped → delivered → returned.
- **Returns** are each brand's responsibility. The platform only displays the brand's return policy on the product page and at checkout; return requests go to the brand.
- **Order refused at delivery:** the brand bears the cost.
- **MVP goal:** a real production launch, not a demo.

## 4. Planned domain entities (NOT implemented unless marked, do not create until asked)

- **Users:** User (built), Preferences, Swipe, Like, Follow
- **Catalog:** Brand, Product, Variant, Category (built, see section 9). ReturnPolicy is currently the `brands.return_policy` text, and Inventory is `product_variants.stock`.
- **Orders:** Cart, Order, SubOrder, Payment, Shipment, ShippingMethod, Return

Design notes:
- The Swipe table will grow very fast (hundreds of swipes per user per day). Think about indexing, partitioning and archiving when it is built.
- Undo requires keeping the last shown items per user session.

## 5. Phases

- **MVP:** mobile swipe + undo + cart + likes + checkout + order tracking, brand dashboard, hybrid shipping with one carrier, admin panel.
- **Phase 2:** brand analytics (impressions, likes, skips, conversion), smarter recommendations, notifications, coupons, follow brands.
- **Phase 3:** Store Builder + subdomains. Will need a `subdomain` column on brands, chosen by the brand (max 63 chars, lowercase a-z/0-9/hyphen, reserved names like www/api/admin blocked). Not now.
- **Phase 4:** custom domains, ML recommendations, brand app.

## 6. Open questions (do NOT assume answers, ask)

If a task depends on one of these, stop and ask. When one is answered, move it to section 3.

- Which shipping company?
- How is shipping displayed when a cart mixes self-shipping and platform-shipping brands?
- Undo depth: one item or several?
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
  models.py        registry that imports every module's models
  core/            config.py (settings), database.py (engine, get_db, Base)
  common/          shared code: models.py (mixins), pagination.py, schemas.py, errors.py, text.py
  modules/<name>/  one folder per domain
alembic/           migrations (async env.py)
scripts/           CLI scripts, run with `uv run python -m scripts.<name>`
tests/             pytest, against a separate `swipe_test` database
docs/              API documentation for the frontend teams (plain text + openapi.json)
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
3. Add its models to the registry in `app/models.py`.
4. Generate a migration, review it, then apply it.

### Rules

- **Async everywhere.** Get DB sessions through the `get_db` dependency. It does not commit; services commit explicitly.
- **Models** inherit the mixins plus `Base`: `class Thing(UUIDMixin, TimestampMixin, Base)`. Use `CreatedAtMixin` instead of `TimestampMixin` for rows that are never edited. Use `pg_enum()` from the same file for enum columns.
- **Model registry:** relationships refer to other models by name, so all models must be loaded before the first query. `app/main.py` and `alembic/env.py` import `app/models.py` for this. Every script that uses the database must too.
- **Relationships** are always `lazy="raise"` (see section 9).
- **Errors:** services raise `HTTPException` directly, like Nest services throwing `ConflictException`.
- **Unique conflicts (409):** let the database decide, and wrap the statement in `conflicts_as_409(db, {"constraint_name": "message"})` from `app/common/errors.py`. Unlisted constraints are re-raised. Do not search the error text, because it contains user input.
- **Pagination:** every list endpoint takes `limit` (default 20, max 100) and `offset` (default 0), and returns `Page[T]`: `{"items", "total", "limit", "offset"}`. Categories are the exception: a brand has few, so they come as a plain array. Use `PageParams` and `paginate()` from `app/common/pagination.py`, with a deterministic `order_by`.
- **Ownership:** in every dashboard endpoint, a brand can only see or modify its own resources. Accessing another brand's resource returns **404, not 403**, so its existence is not revealed. Filter by `brand_id` in the query itself.
- **Public responses** use their own schema (`BrandPublic`), never the owner's (`BrandResponse`). Exact stock numbers are never public, only `in_stock`. A brand's `address`, `latitude` and `longitude` are never public either, because small brands often work from home.
- **Money in JSON** (project-wide): responses always send money as a string with 2 decimals (`"850.00"`), because a JSON number would become a float in the clients. Requests accept a string or a number, and more than 2 decimals is a 422. Use `MoneyIn` and `MoneyOut` from `app/common/schemas.py`.
- **Rules that compare rows** (such as "at least one variant"): lock the parent row with `with_for_update()` first, as `_lock_product()` does in `products/service.py`. Otherwise two simultaneous requests can break the rule together.
- **Free text** in request schemas: `Annotated[str, StringConstraints(...), NoControlChars]`, in that order.
- **Schema changes** always go through an Alembic migration. An autogenerated migration that is unexpectedly empty, or drops tables, usually means a model is missing from `app/models.py`. Autogenerate never drops enum types, so add that to `downgrade()` by hand.
- **Config** comes only from `app/core/config.py`. Never hardcode secrets or read `os.environ` elsewhere. Add new variables to `.env.example` too.
- **API docs:** Every change to an endpoint (new, removed, changed request/response/errors) must update the matching file in docs/ and re-run scripts/export_openapi.py in the same change.
  - Edit the text by hand, in the same template. The JSON under each "Example ...:" line is filled in by `scripts/refresh_doc_examples.py`, which calls the real endpoints. For a new endpoint, add its call to the scenario in that script. Ids and timestamps are fixed, so only files whose endpoints changed should show up in the diff.
  - Every new error message also goes in `docs/00-start/errors.txt`, with what the client should do.
  - `tests/test_docs.py` fails when an endpoint, field, enum value, error message or `openapi.json` is out of date.
- **Packages:** `uv` only (`uv add`, `uv run`), never pip.

## 8. Auth

### Roles

`Role` enum in `app/modules/users/models.py`: `user` (buyer), `brand`, `admin`. All account types share the `users` table. Signup accepts `user` and `brand` only. `phone` is required for both and nullable only for admins (enforced by a DB check).

### Token strategy

- **No cookies, by decision:** tokens are returned in the response body for ALL clients, mobile and web. This is deliberate. Do not add cookie-based auth or move the refresh token to a cookie.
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

## 9. Catalog data model

### Tables

```
users 1──1 brands 1──* brand_categories 1──* products 1──* product_images
                  1──* products                       1──* product_variants
```

| Table | What it is | When its parent is deleted |
|---|---|---|
| `brands` | Brand profile, one per `users` row with role=brand. Name is unique ignoring case (index `uq_brands_name_lower`) | Deleted with the user |
| `brand_categories` | A brand's own categories. Name is unique per brand, ignoring case (index `uq_brand_categories_brand_id_name_lower`) | Deleted with the brand |
| `products` | Belongs to a brand and to one of its categories. | Deleted with the brand. **A category that has products cannot be deleted** (`RESTRICT`) |
| `product_images` | Image URLs ordered by `position`. 0 is the cover shown in the swipe card | Deleted with the product |
| `product_variants` | One size × color combination, unique per product, ignoring the color's case (index `uq_product_variants_product_id_size_color_lower`). `stock` here is the inventory | Deleted with the product |

`brands.address` is the business location, visible only to the brand and to admins. `users.address` is the account's own address, used by buyers.

### Prices

- Prices are in EGP, stored as `Numeric(10, 2)`. Use `Decimal` in Python, never `float`.
- Price lives on the product, so all its variants cost the same.
- `sale_price` is optional and must be above 0 and below `price`.
- `discount_percentage` is a generated column **computed by Postgres. Never set it in code.** It is 0 without a sale price, otherwise rounded to a whole number.

### Category and product must share a brand

Enforced by the database, not the service layer: `products` has a composite foreign key `(category_id, brand_id)` → `brand_categories (id, brand_id)`. Using another brand's category raises an `IntegrityError` on `fk_products_category_id_brand_id_brand_categories`. Services should turn that into a clean HTTP error.

Assigning `product.category` sets only `category_id`, never `brand_id`, so always set `brand_id` yourself.

### Two kinds of category

- `brand_categories` belong to one brand and are named freely ("Hoodies", "Summer collection"). They organise that brand's own catalog.
- `products.gender` (men/women/unisex) and `products.main_category` (clothes/accessories/shoes) are fixed, platform-wide enums. The swipe feed filters on these, using the `ix_products_swipe_feed` index.

### Sizes and colors

- `product_variants.size` is a native Postgres enum (`Size`), so the database rejects anything else. Numeric members are named `N_32` etc. because Python names cannot start with a digit; the stored value is `"32"`.
- `ALLOWED_SIZES` in `app/modules/products/models.py` maps each `MainCategory` to its sizes:
  - clothes: XS, S, M, L, XL, XXL, plus waist sizes 26 to 44
  - shoes: 32 to 46
  - accessories: ONE_SIZE
- A size can belong to several categories: `32` is a waist size and a shoe size. The size alone does not tell you the category.
- `ORDER BY size` sorts smallest to largest, because enums sort in declaration order.
- A new size needs an entry in `ALLOWED_SIZES` and a hand-written migration, because autogenerate does not detect new enum values. Use `ALTER TYPE size ADD VALUE ... BEFORE ...` to keep the sort order, and copy the downgrade from `add_waist_sizes_26_to_31`. Do not write rows with the new value in the same `alembic upgrade` run: Postgres rejects new enum values until the transaction that added them commits.
- Color is free text.

### Loading relationships

Every relationship is `lazy="raise"`. Async SQLAlchemy cannot lazy-load, and `raise` turns a forgotten load into a clear error. `selectin` as a default was rejected because it would run extra queries on every read, such as loading a brand's whole catalog just to read its name. Ask for what each query needs:

```python
select(Product).options(selectinload(Product.images), selectinload(Product.variants))
```

To create rows, set foreign keys directly (`ProductImage(product_id=product.id, ...)`) instead of appending to a relationship that was not loaded.

### Who can see a product

A product is public only when **`product.is_active` AND NOT `product.hidden_by_admin` AND `brand.is_active`**. This applies everywhere: public lists, public detail and the future swipe feed. Use `publicly_visible()` from `products/service.py` (the query must join `Product.brand`), never a copy of the rule.

- `is_active` is the brand's own switch. `hidden_by_admin` and `hidden_reason` can only be changed by an admin, so a brand cannot undo them. The brand sees both on its dashboard.
- Suspending a *user* also suspends their brand, with the same reason, in the same transaction. Reactivating the user does NOT reactivate the brand: the admin decides that separately, and only after the owner is active again (422 until then). Suspending a brand never affects its owner's account.

### Rules the database does NOT enforce (the service layer must)

- The swipe feed (not built yet) must only show products that are active, not hidden by admin, from an active brand, and have at least one variant with stock > 0.
- A product must have 1 to 10 images and at least one variant. Enforced in `products/`.
- A variant's size must match its product's `main_category`. Checked against `ALLOWED_SIZES` in `products/service.py`, both when adding variants and when changing a product's `main_category`. Any new code that writes variants (such as CSV upload) must check it too.
- A brand without a `brands` row cannot create categories or products (section 3). Enforced by `get_current_brand`.
- A brand's user must have role=brand. Enforced by `require_roles(Role.BRAND)`.
- Names of brands, categories and products, and variant colors, are trimmed and repeated inner spaces are collapsed before saving, because the unique indexes ignore case but not spaces. Use `normalize_name()` from `app/common/text.py`.

### Brand endpoints

| Endpoint | Who | Notes |
|---|---|---|
| `POST /brands/me` | role=brand | Completes the profile. 409 if it exists or the name is taken |
| `GET /brands/me` | role=brand | 404 until the profile exists. The dashboard uses this to show "complete your profile" |
| `PATCH /brands/me` | role=brand | Only sent fields change, `null` clears an optional field. Never changes `user_id` or `is_active`. 403 if suspended |
| `GET /brands` | Public | Active brands by name, paginated, optional `search` |
| `GET /brands/{brand_id}` | Public | 404 if missing or suspended |

A suspended brand can only use `GET /brands/me`, which includes `suspension_reason` so that the dashboard can show why. Everything else returns 403 "Brand is suspended".

### Category endpoints

| Endpoint | Who | Notes |
|---|---|---|
| `POST /brands/me/categories` | Brand | `position` defaults to after the last one. 409 if the name exists |
| `GET /brands/me/categories` | Brand | Plain array ordered by `position`, with `products_count` |
| `GET /brands/me/categories/{category_id}` | Brand | 404 if it belongs to another brand |
| `PATCH /brands/me/categories/{category_id}` | Brand | Only sent fields change |
| `DELETE /brands/me/categories/{category_id}` | Brand | 409 if it still has products |
| `PUT /brands/me/categories/order` | Brand | See below |
| `GET /brands/{brand_id}/categories` | Public | Only `id`, `name`, `image_url`, `position`. 404 if the brand is missing or suspended |

"Brand" means `get_current_brand`. `products_count` includes inactive products.

**Reorder contract** (`PUT /brands/me/categories/order`, for drag-and-drop): send `{"category_ids": [...]}` with ALL of the brand's category ids in the new order. Each category's `position` becomes its index, and the reordered list is returned. A missing, extra, duplicate or foreign id returns 422 and changes nothing. If that happens because the list changed in another tab, reload it and try again.

Positions are not unique (`POST` and `PATCH` accept any value), so ties are ordered by creation date.

### Product endpoints

Dashboard, under `/brands/me/products`. All use `get_current_brand`, and return 404 for another brand's product or variant.

| Endpoint | Notes |
|---|---|
| `POST /` | Product with nested `images` (1 to 10 URLs) and `variants` (at least 1), in one transaction |
| `GET /` | Paginated, newest first, includes inactive. Filters: `category_id`, `is_active`, `gender`, `main_category`, `search`, `on_sale`. Items have `cover_image` and `total_stock` |
| `GET /{product_id}` | Full product with images and variants |
| `PATCH /{product_id}` | Product fields only. `sale_price: null` removes the discount. Prices are checked after merging with the current ones |
| `DELETE /{product_id}` | Hard delete, including images and variants |
| `PUT /{product_id}/images` | Replaces the whole list. Positions come from list order, the first is the cover |
| `POST /{product_id}/variants` | Adds one. 409 if the size and color exist |
| `PATCH /{product_id}/variants/{variant_id}` | `stock`, `sku`, `color`. Size cannot change: delete and add again |
| `DELETE /{product_id}/variants/{variant_id}` | 422 for the last variant |

Public, no auth. Only visible products (see "Who can see a product"), otherwise 404:

| Endpoint | Notes |
|---|---|
| `GET /brands/{brand_id}/products` | Paginated, newest first. Filters: `category_id`, `gender`, `main_category`, `on_sale`, `in_stock`. Items have `cover_image`, `in_stock` and `available_sizes` (in stock, smallest first). Sold-out products are listed by default |
| `GET /products/{product_id}` | Full product with brand basics, images and variants |

**Dashboard vs public:** the dashboard sees exact `stock`, `sku`, `is_active`, `hidden_by_admin`, `hidden_reason` and timestamps. The public only sees `in_stock` (true/false) per variant.

`discount_percentage` is read-only, and ignored if sent.

**Deleting products:** Products are hard-deleted for now. Once orders exist, a product that appears in any order must be archived (is_active=false) instead of deleted. Revisit DELETE when building orders.

### Admin endpoints

Under `/admin`, in `app/modules/admin/`. The router itself requires `Role.ADMIN`, so every endpoint added there is protected.

| Endpoint | Notes |
|---|---|
| `GET /admin/brands` | Filters: `is_active`, `search`. Items add `owner_email`, `owner_phone` and `products_count` |
| `PATCH /admin/brands/{brand_id}/status` | `{is_active, reason}`. Hides the brand and its products. 422 when reactivating a brand whose owner is suspended |
| `GET /admin/products` | Filters: `brand_id`, `is_active`, `hidden_by_admin`, `search` |
| `PATCH /admin/products/{product_id}/visibility` | `{hidden, reason}`. Sets `hidden_by_admin` |
| `GET /admin/users` | Filters: `role`, `is_active`, `search` (email, name or phone) |
| `PATCH /admin/users/{user_id}/status` | `{is_active, reason}`. Suspending revokes all refresh tokens and suspends the user's brand. The response includes the brand's status as `brand` (null without one). 422 for admins, so nobody locks out an admin |

`reason` is required when suspending or hiding, and cleared when undoing it.

### Using the current brand in other modules

Every dashboard endpoint except `/brands/me` itself must depend on `get_current_brand` from `app/modules/brands/dependencies.py`:

```python
@router.post("")
async def create_category(
    data: CategoryCreate,
    brand: Annotated[Brand, Depends(get_current_brand)],
    db: DbSession,
) -> ...:
    return await service.create_category(db, brand.id, data)
```

It already includes the role check. It returns 403 "Complete your brand profile first" without a profile, and 403 "Brand is suspended" when `is_active` is false. Take `brand_id` from it, never from the request.

### Not built yet

Bulk product upload (CSV/Excel) and the swipe feed are not built yet. Image upload is still URL-only until storage (Cloudinary/S3) is chosen.

## 10. Clients

| Client | Type | Used by |
|---|---|---|
| Buyer app (Swipe Discovery) | Mobile app | Buyers. Brands use it only to sign up (section 3) |
| Brand Dashboard (complete the brand profile, add products and categories, manage orders) | Web app | Brands |
| Admin panel | Web app | Us |

- All three use the same API under `/api/v1`.
- Brands, categories and products are identified by their UUID in all URLs.
- Brand dashboard endpoints are protected with `get_current_brand` (section 9), which includes `require_roles(Role.BRAND)`. Only `/brands/me` uses `require_roles` directly, because the profile may not exist yet.
- All three authenticate the same way: tokens in the response body, then `Authorization: Bearer <access token>`. No cookies (see section 8).

### CORS

Only the web apps need it; mobile apps are not subject to CORS. Allowed origins come from `CORS_ORIGINS`, a comma-separated list that defaults to `http://localhost:3000`. Add the dashboard and admin URLs there for each environment.

- Use full origins (`https://dashboard.example.com`). Wildcards are rejected at startup.
- `allow_credentials` is off because there are no cookies. Never combine it with `"*"`.
- A new HTTP method or custom request header must also be added to `CORSMiddleware` in `app/main.py`.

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
uv run python -m scripts.refresh_doc_examples         # refill the JSON examples in docs/ (DB must be up)
uv run python -m scripts.export_openapi               # regenerate docs/openapi.json
curl http://localhost:8000/api/v1/health              # check API + DB
```

Only the DB runs in Docker; the API runs locally. Postgres uses host port **5433** by default because 5432 is used by other projects. A developer's `.env` may override it, so check `POSTGRES_PORT` there before connecting.
