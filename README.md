# Pet Care Center

Django REST API for **scheduled veterinary appointments and pet pickup/return** (single-clinic MVP, non-emergency visits).

## Installation

Python 3.12+ and Docker Compose (or an existing Redis server):

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
# Set DJANGO_DEBUG=1 for local development (PowerShell: $env:DJANGO_DEBUG="1")
docker compose up -d --wait redis
python manage.py migrate
python manage.py runserver
```

`runserver` now uses Daphne/ASGI and serves both HTTP and WebSocket, including admin static files in development. Create an administrator only when needed with `python manage.py createsuperuser`.

Configuration examples are in [.env.example](.env.example). Export variables in your shell; the file is not loaded automatically. Redis is bound to loopback by Compose. Database 0 is used for the cache, database 1 for channel messages. Redis contains disposable data; the application database remains the source of truth. To stop the local service: `docker compose stop redis`.

Default local API prefix: `/api/`.

## Accounts and roles

All people sign up through `/api/auth/register/`. Accounts do **not** select a clinic role at registration. Clinic administrators invite users, who accept a one-time invitation once registered with the invited email. Memberships store `clinic_admin`, `clinic_staff` or `clinic_transport`.

Bootstrap the first clinic and its administrator in Django Admin (or create a clinic with your superuser via API). Admin login: `/admin/`.

Authentication endpoints:
- `POST /api/auth/register/`
- `POST /api/auth/login/` → `{"token":"..."}`
- `POST /api/auth/logout/`
- `GET/PATCH /api/auth/me/`

For authenticated requests: `Authorization: Token <token>`.

## API endpoints

| Endpoint | Methods | Purpose |
|---|---|---|
| `/api/clinics/` | GET, POST (superuser) | Clinic catalogue |
| `/api/clinics/{id}/` | GET, PATCH (clinic admin) | Clinic details |
| `/api/clinics/{id}/dashboard/` | GET (clinic staff/admin) | Clinic counters and next bookings |
| `/api/memberships/` | GET, PATCH individual | View/manage existing clinic roles |
| `/api/invitations/` | GET, POST (clinic admin) | Invite staff, obtain one-time token |
| `/api/invitations/accept/` | POST | Accept token with matching email |
| `/api/pets/` | GET, POST, PATCH, DELETE | Owner profiles; clinic staff medical notes |
| `/api/services/` | GET, POST, PATCH, DELETE | Catalogue, admin manages services |
| `/api/appointments/` | GET, POST | View/create bookings |
| `/api/appointments/{id}/reschedule/` | POST | Change appointment time |
| `/api/appointments/{id}/cancel/` | POST | Cancel before confirmed transport |
| `/api/appointments/{id}/complete/` | POST (clinic staff/admin) | Mark visit done |
| `/api/transport/` | GET, POST | View/request pickup and return |
| `/api/transport/{id}/advance/` | POST | Approve/assign driver or update journey status |

Transport status flow: `requested → confirmed → picked_up → at_clinic → returned` (or `requested → rejected`).

## Redis cache

Anonymous `GET /api/clinics/` responses are cached for 60 seconds (`CLINIC_CACHE_TTL`; set to `0` to disable). Authenticated requests, requests with query parameters and reads inside database transactions bypass the cache. Personal records and permissions are never cached.

Clinic saves/deletions invalidate the cache **after transaction commit**, including changes made through Django Admin. Versioned keys prevent an earlier in-flight response from overwriting the new generation. Bulk ORM updates and raw SQL bypass model signals: call `transaction.on_commit(invalidate_catalogue)` from `apps.clinics.cache` after such changes. Redis failures fall back to database reads and emit a warning. If invalidation fails, an old cache entry can remain until its TTL expires.

## WebSocket updates

Subscribe to `/ws/appointments/<id>/` or `/ws/transport/<id>/` after obtaining the object ID through REST. The socket is read-only. Send the login token in the **first JSON message within 5 seconds**, never in the URL:

```javascript
// token comes from POST /api/auth/login/; id is an appointment the user can view.
const scheme = location.protocol === "https:" ? "wss" : "ws";
const socket = new WebSocket(`${scheme}://${location.host}/ws/appointments/${id}/`);
socket.onopen = () => socket.send(JSON.stringify({ type: "authenticate", token }));
socket.onmessage = async ({ data }) => {
  const event = JSON.parse(data);
  if (event.type === "ready" || event.type === "changed") {
    const response = await fetch(`/api/appointments/${event.id}/`, {
      headers: { Authorization: `Token ${token}` },
    });
    if (response.ok) renderAppointment(await response.json());
  }
};
```

Messages are `{"type":"ready","resource":"appointment","id":1}` and `{"type":"changed","resource":"appointment","id":1}` (or `resource: "transport"`). Clients may send `{"type":"ping"}` and receive `{"type":"pong"}`. Apply the same pattern to `/api/transport/<id>/`. Implement reconnect with backoff and refetch after every `ready`; refresh periodically as a fallback. Reconnect long-lived sockets at least once per hour.

REST and WebSocket share the same visibility rules. Owners and clinic staff/admins can subscribe to their appointments and transport requests; assigned active drivers can subscribe to their transport requests. Token validity and access are checked again before each event or application ping, so logout, user deactivation or role revocation stops further delivery. Configure exact browser origins using `WEBSOCKET_ALLOWED_ORIGINS` (comma-separated, including scheme and port). Unlisted or missing origins are rejected; non-browser clients must also send an allowed Origin header.

Close codes: `4400` invalid message, `4401` missing/revoked authentication, `4403` inaccessible or missing resource, `1013` Redis temporarily unavailable. The maximum inbound application message is 2 KiB.

Notifications run after a successful commit, including model saves from Admin. Rollbacks emit no events. Payloads contain only object IDs; retrieve current data through REST. Delivery is best effort, with no replay or guaranteed delivery during Redis outages. `QuerySet.update()`, bulk operations and raw SQL bypass signals; use `transaction.on_commit(lambda: publish_change("appointment", appointment_id))` from `apps.booking.events` when those operations need notifications.

## Logging and health checks

Application logs are JSON on stderr, with timestamp, level, event, request ID, route template, HTTP status and duration. Each HTTP response contains `X-Request-ID`. Error logs include exception type and stack locations; request bodies, tokens, headers, query strings, exception messages and local variables are excluded. Set `LOG_LEVEL` to control verbosity; use your deployment's log collector for retention and rotation.

- `GET /health/live/`: process responds (`200`).
- `GET /health/ready/`: checks database query, cache read/write and channel Redis connectivity (`200` when all pass, `503` otherwise).

For an ASGI deployment, run Daphne behind your HTTPS proxy (which must forward WebSocket upgrades):

```bash
daphne -b 127.0.0.1 -p 8000 --access-log /dev/null \
  --websocket_timeout 3600 --websocket-max-message-size 2048 \
  --websocket-max-frame-size 2048 settings.asgi:application
```

The application already logs HTTP requests; disabling Daphne's separate access log avoids recording raw URLs. Configure static/media serving separately outside development. Redis cache and channel URLs may use `rediss://` and injected credentials for a hosted Redis instance; do not expose the development Compose Redis port publicly.

Example owner booking payload:

```json
{"clinic": 1, "pet": "pet-uuid", "service": 1, "starts_at": "2026-11-12T09:00:00Z"}
```

Example transport request:

```json
{"appointment": 1, "pickup_address": "Example address", "contact_phone": "+77000000000"}
```

Example staff approval: `{"status":"confirmed","assigned_driver":2}`.

## Tests and deployment caveats

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate
python manage.py test apps.users apps.clinics apps.pets apps.booking apps.core
```

Start Redis before running tests. The suite exercises actual Redis caching and channel delivery, transaction rollback/commit behavior, permission revocation, broker failure handling, HTTP logging and readiness. CI starts its own Redis service and uses Redis databases 14/15. Run tests only against a disposable development/test Redis instance.

The transport portal at `/` is served from `src/` by Django. For production, configure `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS`, HTTPS, a durable DB such as PostgreSQL, email delivery, file upload security and appropriate logging. SQLite cannot provide PostgreSQL row-lock guarantees for concurrent overlap checks.

## Решения

- C1: `apps/booking/statuses.py` is the canonical status dictionary. US-04
  "Requested" creates an appointment as `booked`; clinic confirmation is not required.
- Transport ends at `returned`. Migration 0002 maps legacy `returning` to
  `at_clinic` and legacy `completed` to `returned`. Reversing maps `at_clinic`
  to `returning` and `returned` to `completed`; the former merges two historical
  states, so an exact restoration of their original distinction requires a backup.
- Release 3 / Post-MVP payments, tracking and pharmacy are approved scope additions
  (C16-C18). The team owns the formal PM/sponsor Change Request signatures.
- C17's legacy `returning` reference means `at_clinic` after C1; it does not
  introduce an additional transport status.

### C2: API errors and resource privacy

REST errors use `{"code": "...", "detail": "...", "fields": {"field": ["message"]}}`.
Validation is 400; unauthenticated 401; forbidden 403; missing 404; conflicts 409;
throttling 429. Slot conflicts on creation/rescheduling use `slot_conflict` and
request another time. Duplicate registration uses `email_exists`.
Existing inaccessible pet UUIDs return 403; missing UUIDs return 404. Pet lists
remain restricted to the owner and authorized clinic personnel. Other resources
retain 404 for inaccessible objects to avoid disclosing their existence.
Historical migrations intentionally retain frozen status values, independently
of the current status dictionary.

### C3: Transport details and audit history

`pickup_address` is required; omitted `return_address` defaults to pickup.
Requests include `contact_phone`, `handling_notes` and read-only `history`.
Staff `advance` accepts `staff_notes`; rejection requires `rejection_reason` and
leaves the appointment booked. Each transition records actor, previous/new state,
note and timestamp in the same transaction. Cancelling an appointment also records
the automatic rejection of requested transport. Owners and clinic managers see
staff notes/rejection reasons; drivers receive neither these fields nor audit
notes/actors. Existing role and invitation rules remain unchanged.

### C4: On-site payment

Appointments expose read-only `payment_status` (default `pending_on_site`).
Clinic staff/admin may supply `paid_on_site` to `complete`; owners cannot mark
payments. Completion and payment marking are atomic. C16 will replace this interim
field with a computed Payment-backed status.

### C5: Availability and clinic hours

`GET /api/clinics/{id}/slots/?service=<id>&date=YYYY-MM-DD` returns date,
IANA timezone and 30-minute candidate slots with availability. Past slots and
visits outside opening hours are omitted; occupied candidates remain visible as
`available=false`. Booking and rescheduling use the same availability function.
`Clinic.timezone` defaults to `Asia/Almaty`; `opening_hours` uses weekday keys and
sorted non-overlapping intervals such as `{"mon": [["09:00", "18:00"]]}`.
Missing weekdays are closed. An empty object preserves unrestricted legacy hours.
A visit may end exactly at closing; overnight opening intervals are not supported.

### C6: Clinic overview

`GET /api/overview/` returns `clinic`, `counters`, enriched `appointments` with
nested transport, and `transport_queue`. Staff/admin (or superuser) only.
Choose `clinic` when more than one is managed; optional `date_from`, `date_to`
(inclusive UTC dates) and appointment `status` filter all sections consistently.
The existing clinic dashboard remains available with pet/service names and
`has_transport`. Overview joins related objects in one query rather than querying
per appointment; queue excludes rejected/returned transport.

### C7: Atomic booking with transport

Appointment creation accepts optional nested `transport` with pickup/return address,
contact phone and handling notes. Both objects commit together or neither exists.
Responses include pet/service/clinic names, service duration, ends_at, payment status
and a compact transport object (or null). Clinic personnel also receive owner_name.
Related records are joined on lists; WebSocket signals remain after-commit only.

### C8: In-app reminders

`GET /api/reminders/?hours=72` returns the authenticated owner's upcoming booked
appointments and confirmed pickups only. No email or SMS is sent. `hours` must be
an integer from 1 to 8760. Pickup reminders use appointment time because the MVP
has no separately scheduled pickup time; confirm exact pickup timing with staff.

### C9: Lists and filters

Appointments, transport, pets, services, memberships and invitations use
`{count,next,previous,results}` pagination: page size 20, `page_size` 1–100.
Clinic catalogue responses/cache are unchanged. Appointment filters: status,
clinic, pet, date_from/date_to (inclusive UTC dates), search (pet name), ordering.
Transport filters: status, clinic, assigned_driver, date_from/date_to, ordering.
Ordering accepts id, status, starts_at and created_at (appointments) or updated_at
(transport), comma-separated with optional `-` prefix. Invalid values return 400;
filters apply after visibility restrictions, including for superusers.

### C10: Account role and driver directory

`/api/auth/me/` includes read-only active memberships of active clinics and role.
Display priority is admin > staff > driver > owner; superusers display as admin.
This display field grants no permissions and PATCH cannot change it.
`GET /api/clinics/{id}/drivers/` is for that clinic's staff/admin, returning active
drivers' id, first_name and last_name only (no email or phone).

### C11: Render deployment and PostgreSQL

1. Create a Render PostgreSQL database and Key Value instance in the same region.
2. Create a Docker Web Service connected to this repository (Dockerfile below).
3. Set DJANGO_SECRET_KEY (random secret), DJANGO_DEBUG=0, DJANGO_ALLOWED_HOSTS
   (exact hostname), DATABASE_URL (internal PostgreSQL URL), REDIS_URL and
   CHANNEL_REDIS_URL (internal Redis URLs, databases 0 and 1), and exact
   WEBSOCKET_ALLOWED_ORIGINS. Environment files are not automatically loaded.
4. Deploy. Startup runs migrate and collectstatic then Daphne on PORT (8000 default).
5. Check `/health/live/` and `/health/ready/`; create the first superuser through
   an authorized shell. Static admin assets are served by WhiteNoise.

Local development defaults to SQLite and requires DJANGO_DEBUG=1 for development
static/media serving. CI runs SQLite and PostgreSQL with disposable Redis.
The PostgreSQL-only two-request race test is skipped on SQLite, whose locks do
not provide equivalent guarantees. Do not point test runners at shared Redis.

Free hosting is for a demonstration: [Render free-tier documentation](https://render.com/docs/free)
states PostgreSQL expires after 30 days and the web filesystem is ephemeral.
Uploaded pet photos therefore need durable object storage for a lasting deployment;
this deployment configuration does not make local media durable. No live hosting
resources are created by these repository changes.

### C12: Browser origins and auth rate limits

CORS_ALLOWED_ORIGINS and CSRF_TRUSTED_ORIGINS accept comma-separated exact origins,
never `*`. WebSocket uses the CORS origin list; legacy WEBSOCKET_ALLOWED_ORIGINS is
a fallback only when CORS_ALLOWED_ORIGINS is unset. Login/register throttle by
client IP via Redis, configured by AUTH_LOGIN_RATE (60/min) and AUTH_REGISTER_RATE
(30/hour). Exceeding a limit returns the standard 429 envelope and Retry-After.
Configure proxy forwarding/trust at deployment so untrusted clients cannot choose
arbitrary forwarded IPs. DRF cache-based throttling is best-effort under concurrency.

DATABASE_URL unset **or empty** selects SQLite, including the SQLite CI matrix job.

### C13: OpenAPI and Postman

`GET /api/schema/` serves OpenAPI; `/api/docs/` serves Swagger UI only when
DJANGO_DEBUG=1. Custom actions, filters, error envelopes and response types are
annotated. Regenerate checked-in artifacts with:

```bash
python manage.py spectacular --validate --fail-on-warn --file docs/openapi.yaml
python scripts/export_postman.py
```

Import `docs/PetCareCenter.postman_collection.json`, set base_url/token and request
variables (IDs, date, starts_at). Examples are templates, not production records.
CI fails on OpenAPI warnings or validation errors.

### C14: Acceptance tests and coverage

CI enforces at least 90% executable-line coverage across booking, users, clinics
and pets (tests and historical migrations excluded). Run `coverage run manage.py
test apps.users apps.clinics apps.pets apps.booking apps.core`, then
`coverage report --fail-under=90`. The suite covers the complete owner journey,
role/owner boundaries, revoked roles and users, invalid transitions, rollback,
query counts and real Redis WebSocket delivery. PostgreSQL additionally exercises
concurrent reservation. This is line coverage, not a claim that every possible
concurrent failure or branch has been exhaustively tested.

### C15: Demo data

Run `python manage.py seed_demo` with DJANGO_DEBUG=1 (or deliberately supply
`--force`). It creates one clinic, admin/staff/driver, two owners with pets and
four services with fictional contact details. Accounts are
`admin|staff|driver|owner1|owner2@petcare.example`; initial demo password is
`DemoOnly-2026!` or `--password <value>`. These are public demonstration credentials.
Repeated runs do not duplicate records or reset existing passwords/roles.

### C16 / Release 3: Payments

`POST /api/payments/` accepts appointment and method (on_site or online) with
required `Idempotency-Key` (1–128 characters). Keys are scoped to owner; reuse for
a different target/method returns 409. One invoice is allowed per appointment.
`GET /api/payments/` lists own payments or payments of managed clinics;
foreign direct access returns 403. Staff can POST `/{id}/mark-paid/` for on-site
payments; clinic admins can POST `/{id}/refund/` with a Decimal amount. Partial
refunds remain paid; full refunds become refunded. Refunds cannot exceed the
remaining paid amount. Each status change has a PaymentEvent audit record.

`POST /api/payments/webhook/<provider>/` is public without token authentication.
Mock webhooks require X-Payment-Signature: hex HMAC-SHA256 of the exact JSON body
with PAYMENT_WEBHOOK_SECRET. Body: event_id, payment_id, status (paid/failed/cancelled),
amount, currency. Replays do not repeat state changes; amounts/currency must match.
No card data is accepted, stored or logged; unsupported input fields are rejected.
MockProvider performs no real charge and returns no external checkout URL. Real
provider selection uses PAYMENT_PROVIDER; the disabled Halyk scaffold fails closed
with 503 until implemented and merchant credentials are supplied via environment.
Halyk ePay was selected as the Kazakhstan integration target because it publishes
[hosted payment documentation](https://epayment.kz/en-US/docs). No live payment
processing is enabled by this repository.

Appointment price_snapshot freezes the price at booking. Migration preserves
legacy paid_on_site invoices; historical prices unavailable before this change
are initialized from the then-current service price. payment_status is now computed
from Payment, retaining pending_on_site/paid_on_site labels for on-site payments.
Permitted appointment cancellation automatically refunds the entire remaining paid
amount or cancels a pending payment, within the same transaction. No cancellation
fee is charged. Existing confirmed-transport cancellation restriction still applies.
Order payments are connected in C18. Refund requests are explicit operations;
clients must not automatically retry a successful partial refund.

### C17 / Release 3: Trip locations and ETA

`POST /api/transport/{id}/location/` accepts lat/lng, accuracy (metres), optional
speed (m/s), only from the assigned active driver during confirmed/picked_up/at_clinic.
Recorded timestamps are server-controlled; latitude/longitude ranges, finite speed
and accuracy are validated. LOCATION_RATE defaults to 20/min per driver/trip.
GET location and GET eta are visible only to the owner, clinic personnel or assigned
active driver while the trip is active; returned/rejected trips deny location access.
Existing foreign trips return 403. The last point is stored separately from history.
`python manage.py purge_locations` removes points older than LOCATION_RETENTION_DAYS
(default 30); run daily via the host scheduler. The command also removes stale latest
points. No location is put in public clinic responses, shared catalogue cache or logs.

Clinic latitude/longitude are optional write-only API fields; transport accepts
pickup_latitude/pickup_longitude and return_latitude/return_longitude. MockGeocoder
returns unknown rather than fabricating coordinates; clients may supply coordinates.
MockRouter returns a straight-line estimate at 30 km/h, explicitly marked estimated;
this is not a road route or live traffic prediction. OSRM/OpenRouteService scaffold
fails closed until configured/implemented. Manual driver assignment remains required;
the optional suggest-driver endpoint is not implemented.

WebSocket transport subscribers receive `{type: "location", id, lat, lng}` after
commit, with token/role and active-trip checks before each delivery. Logout, revoked
membership and completed trips prevent subsequent coordinates being delivered.
Geodata is personal; drivers send positions only during active trips. No third-party
geocoding/routing requests or transfer of geodata occur with the default adapters.

### C18 / Release 3: Pharmacy and orders

Authenticated `GET /api/products/?clinic=<id>` lists active clinic products.
Product/category CRUD and `/api/stock/` CRUD require clinic_admin. Product deletion
is soft to preserve historical orders. Category/stock ownership cannot be moved
between clinics/products. Stock quantity is nonnegative at API and database levels.

`POST /api/orders/`: clinic, optional pet/appointment, nonempty items
`[{"product": 1, "quantity": 2}]`. Clinic is required for every order; a pet owned by
the purchaser is required for prescription products. A valid unexpired prescription
must match that exact pet, product and clinic. Note-only prescriptions are stored
but cannot authorize purchases. `POST /api/prescriptions/` requires clinic staff/admin
and accepts clinic, pet, optional product, staff-authored note and expires_at.
No dosage or medical recommendations are generated.

Orders reserve stock atomically at creation, fixing OrderItem unit_price and total.
Concurrent purchases of the final unit yield one success and one 409 out_of_stock
on PostgreSQL. Owners see only their orders; personnel see their own clinic's.
Staff advance `/api/orders/{id}/confirm|ready|pickup/` through
pending → confirmed → ready → picked_up. Owner or clinic personnel may cancel before
pickup; cancellation returns stock once and refunds remaining paid amounts. Repeated
cancellation is harmless. Fulfilment does not require prepayment (on-site payment is
allowed). Cancelled/picked-up orders cannot resume or be edited.

Payments accept **exactly one** appointment or order. `POST /api/payments/` with
`{"order": "uuid"}` uses the same Idempotency-Key contract, clinic visibility,
on-site marking, signed webhook and refund rules. The reserved order UUID column
is migrated to a real foreign key without dropping its values.
`seed_demo` now also creates two products, stock and a mock pending invoice; reruns
never replenish stock or change existing invoices.

## Final verification and known limits

C1-C18 are implemented in separate commits; see [implementation report](docs/IMPLEMENTATION.md).
Each of booking, users, clinics, pets, payments, tracking and pharmacy has its own
90% coverage gate. Tests use disposable Redis; restart/clear **only your dedicated
test instance** between repeated suite runs so auth throttle counters do not persist.
Browser CORS explicitly permits Idempotency-Key; OpenAPI/Postman include required
payment/webhook headers. Postman public auth endpoints do not inherit a token.

Remaining operational work: team PM/sponsor Change Request signatures, selecting
and provisioning the Render account, durable photo storage, and merchant onboarding
plus implementation/verification of the real provider scaffolds. No live service
or real payment has been deployed/charged. Mock routes are estimates; optional
automatic driver suggestions remain unimplemented. Frontend, teleconsultations,
card storage/processing, social login, MFA and medical advice generation remain
outside this backend delivery. SQLite race tests are skipped; PostgreSQL CI checks
slot, payment and stock races. Real provider network failures need provider-specific
idempotent reconciliation before enabling a production adapter.

## Temporary team registration

With `python manage.py runserver` or `DJANGO_DEBUG=1`, staff and drivers can
register and sign in immediately without a Team invitation. The default
development mode creates or reuses **PetCare Demo** (the `seed_demo` clinic)
and grants access only to that clinic. It never creates seed users or restores
disabled memberships. Run `seed_demo` separately for fictional appointments.

Send `team_role` as `clinic_staff` or `clinic_transport` to
`POST /api/auth/register/`. Omit it for owners. Administrators cannot self-register.

Outside development, registration for clinic roles defaults to closed.
Set `OPEN_TEAM_REGISTRATION=0` to close it even in development, or `demo`
to limit it to the fictional clinic. Use `OPEN_TEAM_REGISTRATION=1` **only
on a dedicated test database** to enroll in the first active clinic ordered
by name and ID. An empty test database starts with PetCare Demo. Anyone
registering as staff can read that clinic's records.
Restart the server after changing the setting.

## Direct transport requests

Run `python manage.py migrate` before updating either client. The driver saves
their first and last name, phone, vehicle model, color and license plate at
`PATCH /api/auth/driver-profile/` with `accepting_requests` enabled. Turning it
off hides the driver from new requests without cancelling existing trips.

* `GET /api/clinics/{id}/transport-drivers/` lists available drivers at the
  booked clinic with names and vehicle descriptions.
* Send `driver_id` with `POST /api/transport/` or in the `transport` object of
  `POST /api/appointments/`. Older clients can still send unassigned requests.
* The chosen driver calls `POST /api/transport/{id}/advance/` with
  `{"status":"confirmed"}` or `{"status":"rejected","rejection_reason":"..."}`.
  Confirmation saves the driver's details for this trip. The owner can read
  them in the transport response under `driver`. Subsequent handoffs use
  `picked_up`, `at_clinic` and `returned`.
