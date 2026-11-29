# Backend implementation report

Scope: Group 11 backend and API contract, C1-C18. No frontend or live deployment.

Each task below has a separate commit and was checked with Django system checks, migration consistency and the complete then-current test suite against dedicated disposable Redis. New app tests were included when introduced.

Final local suite: 88 tests reported, OK, with 3 PostgreSQL-only concurrency tests skipped on SQLite. Total executable-line coverage: 94%. Per-app rounded coverage: booking 93%, users 91%, clinics 91%, pets 94%, payments 99%, tracking 99%, pharmacy 96%. Historical migrations and tests are excluded from coverage.

PostgreSQL CI runs actual two-request races for slot reservation, payment creation/marking and the last stock unit. OpenAPI validation fails on warnings. CI results: [PR #4 checks](https://github.com/akoncore/PetCareCenter/pull/4/checks).

## Task history

### C1: centralize booking statuses and migrate transport lifecycle

Commit: `35269d5`. System check: passed. Migration consistency: passed. Suite: 40 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/migrations/0002_alter_transportrequest_status.py](../apps/booking/migrations/0002_alter_transportrequest_status.py), [apps/booking/models.py](../apps/booking/models.py), [apps/booking/statuses.py](../apps/booking/statuses.py), [apps/booking/test_statuses.py](../apps/booking/test_statuses.py), [apps/booking/tests.py](../apps/booking/tests.py), [apps/booking/views.py](../apps/booking/views.py).

Test files added/updated: [apps/booking/test_statuses.py](../apps/booking/test_statuses.py), [apps/booking/tests.py](../apps/booking/tests.py).

### C2: standardize API errors and conflict responses

Commit: `1e1a071`. System check: passed. Migration consistency: passed. Suite: 43 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/tests.py](../apps/booking/tests.py), [apps/booking/views.py](../apps/booking/views.py), [apps/core/exceptions.py](../apps/core/exceptions.py), [apps/core/test_errors.py](../apps/core/test_errors.py), [apps/pets/tests.py](../apps/pets/tests.py), [apps/pets/views.py](../apps/pets/views.py), [apps/users/serializers.py](../apps/users/serializers.py), [apps/users/views.py](../apps/users/views.py), [settings/settings.py](../settings/settings.py).

Test files added/updated: [apps/booking/tests.py](../apps/booking/tests.py), [apps/core/test_errors.py](../apps/core/test_errors.py), [apps/pets/tests.py](../apps/pets/tests.py).

### C3: audit transport transitions and protect staff notes

Commit: `45fcef1`. System check: passed. Migration consistency: passed. Suite: 46 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/access.py](../apps/booking/access.py), [apps/booking/migrations/0003_transportrequest_rejection_reason_and_more.py](../apps/booking/migrations/0003_transportrequest_rejection_reason_and_more.py), [apps/booking/models.py](../apps/booking/models.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/test_statuses.py](../apps/booking/test_statuses.py), [apps/booking/test_transport_details.py](../apps/booking/test_transport_details.py), [apps/booking/views.py](../apps/booking/views.py).

Test files added/updated: [apps/booking/test_statuses.py](../apps/booking/test_statuses.py), [apps/booking/test_transport_details.py](../apps/booking/test_transport_details.py).

### C4: record on-site payment during atomic visit completion

Commit: `45769fc`. System check: passed. Migration consistency: passed. Suite: 47 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/migrations/0004_appointment_payment_status.py](../apps/booking/migrations/0004_appointment_payment_status.py), [apps/booking/models.py](../apps/booking/models.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/statuses.py](../apps/booking/statuses.py), [apps/booking/test_transport_details.py](../apps/booking/test_transport_details.py), [apps/booking/views.py](../apps/booking/views.py).

Test files added/updated: [apps/booking/test_transport_details.py](../apps/booking/test_transport_details.py).

### C5: share slot availability and enforce clinic opening hours

Commit: `1d06750`. System check: passed. Migration consistency: passed. Suite: 50 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/availability.py](../apps/booking/availability.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/test_availability.py](../apps/booking/test_availability.py), [apps/clinics/migrations/0003_clinic_timezone.py](../apps/clinics/migrations/0003_clinic_timezone.py), [apps/clinics/models.py](../apps/clinics/models.py), [apps/clinics/serializers.py](../apps/clinics/serializers.py), [apps/clinics/views.py](../apps/clinics/views.py).

Test files added/updated: [apps/booking/test_availability.py](../apps/booking/test_availability.py).

### C6: provide isolated clinic overview with constant query count

Commit: `3723c61`. System check: passed. Migration consistency: passed. Suite: 52 tests reported, OK.

Changed files: [README.md](../README.md), [apps/clinics/overview.py](../apps/clinics/overview.py), [apps/clinics/test_overview.py](../apps/clinics/test_overview.py), [apps/clinics/views.py](../apps/clinics/views.py), [settings/urls.py](../settings/urls.py).

Test files added/updated: [apps/clinics/test_overview.py](../apps/clinics/test_overview.py).

### C7: create bookings and transport atomically with enriched responses

Commit: `57db086`. System check: passed. Migration consistency: passed. Suite: 54 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/access.py](../apps/booking/access.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/test_availability.py](../apps/booking/test_availability.py), [apps/booking/views.py](../apps/booking/views.py).

Test files added/updated: [apps/booking/test_availability.py](../apps/booking/test_availability.py).

### C8: add owner-scoped in-app appointment and pickup reminders

Commit: `ee0eb48`. System check: passed. Migration consistency: passed. Suite: 55 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/reminders.py](../apps/booking/reminders.py), [apps/booking/test_availability.py](../apps/booking/test_availability.py), [settings/urls.py](../settings/urls.py).

Test files added/updated: [apps/booking/test_availability.py](../apps/booking/test_availability.py).

### C9: paginate private lists and validate booking filters

Commit: `1c0c338`. System check: passed. Migration consistency: passed. Suite: 56 tests reported, OK.

Changed files: [README.md](../README.md), [apps/booking/filters.py](../apps/booking/filters.py), [apps/booking/test_availability.py](../apps/booking/test_availability.py), [apps/booking/views.py](../apps/booking/views.py), [apps/clinics/views.py](../apps/clinics/views.py), [apps/core/pagination.py](../apps/core/pagination.py), [apps/pets/views.py](../apps/pets/views.py), [apps/users/views.py](../apps/users/views.py).

Test files added/updated: [apps/booking/test_availability.py](../apps/booking/test_availability.py).

### C10: expose active account roles and restricted driver directory

Commit: `e0e7ab6`. System check: passed. Migration consistency: passed. Suite: 57 tests reported, OK.

Changed files: [README.md](../README.md), [apps/clinics/test_overview.py](../apps/clinics/test_overview.py), [apps/clinics/views.py](../apps/clinics/views.py), [apps/users/serializers.py](../apps/users/serializers.py).

Test files added/updated: [apps/clinics/test_overview.py](../apps/clinics/test_overview.py).

### C11: configure PostgreSQL deployment and concurrent booking CI

Commit: `bec312a`. System check: passed. Migration consistency: passed. Suite: 57 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.dockerignore](../.dockerignore), [.env.example](../.env.example), [.github/workflows/django.yml](../.github/workflows/django.yml), [Dockerfile](../Dockerfile), [README.md](../README.md), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/test_concurrency.py](../apps/booking/test_concurrency.py), [requirements.txt](../requirements.txt), [settings/settings.py](../settings/settings.py), [start.sh](../start.sh).

Test files added/updated: [apps/booking/test_concurrency.py](../apps/booking/test_concurrency.py).

### C12: align browser origins and throttle authentication endpoints

Commit: `75fa628`. System check: passed. Migration consistency: passed. Suite: 59 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.env.example](../.env.example), [README.md](../README.md), [apps/core/test_browser_security.py](../apps/core/test_browser_security.py), [apps/users/throttles.py](../apps/users/throttles.py), [apps/users/views.py](../apps/users/views.py), [requirements.txt](../requirements.txt), [settings/settings.py](../settings/settings.py).

Test files added/updated: [apps/core/test_browser_security.py](../apps/core/test_browser_security.py).

### C13: validate OpenAPI contracts and export Postman collection

Commit: `598f21d`. System check: passed. Migration consistency: passed. Suite: 61 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.github/workflows/django.yml](../.github/workflows/django.yml), [README.md](../README.md), [apps/booking/reminders.py](../apps/booking/reminders.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/views.py](../apps/booking/views.py), [apps/clinics/overview.py](../apps/clinics/overview.py), [apps/clinics/views.py](../apps/clinics/views.py), [apps/core/contracts.py](../apps/core/contracts.py), [apps/core/schema.py](../apps/core/schema.py), [apps/core/test_schema.py](../apps/core/test_schema.py), [apps/pets/views.py](../apps/pets/views.py), [apps/users/serializers.py](../apps/users/serializers.py), [apps/users/views.py](../apps/users/views.py), [docs/PetCareCenter.postman_collection.json](../docs/PetCareCenter.postman_collection.json), [docs/openapi.yaml](../docs/openapi.yaml), [requirements.txt](../requirements.txt), [scripts/export_postman.py](../scripts/export_postman.py), [settings/settings.py](../settings/settings.py), [settings/urls.py](../settings/urls.py).

Test files added/updated: [apps/core/test_schema.py](../apps/core/test_schema.py).

### C14: cover end-to-end acceptance and enforce 90 percent coverage

Commit: `0dc3a3b`. System check: passed. Migration consistency: passed. Suite: 66 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.coveragerc](../.coveragerc), [.github/workflows/django.yml](../.github/workflows/django.yml), [README.md](../README.md), [apps/booking/test_availability.py](../apps/booking/test_availability.py), [apps/booking/test_journey.py](../apps/booking/test_journey.py), [apps/users/test_permissions.py](../apps/users/test_permissions.py), [requirements.txt](../requirements.txt).

Test files added/updated: [apps/booking/test_availability.py](../apps/booking/test_availability.py), [apps/booking/test_journey.py](../apps/booking/test_journey.py), [apps/users/test_permissions.py](../apps/users/test_permissions.py).

### C15: seed idempotent fictional demo accounts and clinic data

Commit: `41c5e4e`. System check: passed. Migration consistency: passed. Suite: 68 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [README.md](../README.md), [apps/clinics/management/__init__.py](../apps/clinics/management/__init__.py), [apps/clinics/management/commands/__init__.py](../apps/clinics/management/commands/__init__.py), [apps/clinics/management/commands/seed_demo.py](../apps/clinics/management/commands/seed_demo.py), [apps/clinics/test_seed.py](../apps/clinics/test_seed.py).

Test files added/updated: [apps/clinics/test_seed.py](../apps/clinics/test_seed.py).

### C16: add idempotent payments, signed mock webhooks and audited refunds

Commit: `2747c35`. System check: passed. Migration consistency: passed. Suite: 75 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.coveragerc](../.coveragerc), [.env.example](../.env.example), [.github/workflows/django.yml](../.github/workflows/django.yml), [README.md](../README.md), [apps/booking/access.py](../apps/booking/access.py), [apps/booking/migrations/0005_remove_appointment_payment_status_and_more.py](../apps/booking/migrations/0005_remove_appointment_payment_status_and_more.py), [apps/booking/models.py](../apps/booking/models.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/views.py](../apps/booking/views.py), [apps/clinics/management/commands/seed_demo.py](../apps/clinics/management/commands/seed_demo.py), [apps/payments/__init__.py](../apps/payments/__init__.py), [apps/payments/migrations/0001_initial.py](../apps/payments/migrations/0001_initial.py), [apps/payments/migrations/__init__.py](../apps/payments/migrations/__init__.py), [apps/payments/models.py](../apps/payments/models.py), [apps/payments/providers.py](../apps/payments/providers.py), [apps/payments/serializers.py](../apps/payments/serializers.py), [apps/payments/services.py](../apps/payments/services.py), [apps/payments/test_concurrency.py](../apps/payments/test_concurrency.py), [apps/payments/test_migration.py](../apps/payments/test_migration.py), [apps/payments/tests.py](../apps/payments/tests.py), [apps/payments/urls.py](../apps/payments/urls.py), [apps/payments/views.py](../apps/payments/views.py), [docs/PetCareCenter.postman_collection.json](../docs/PetCareCenter.postman_collection.json), [docs/openapi.yaml](../docs/openapi.yaml), [settings/settings.py](../settings/settings.py), [settings/urls.py](../settings/urls.py).

Test files added/updated: [apps/payments/test_concurrency.py](../apps/payments/test_concurrency.py), [apps/payments/test_migration.py](../apps/payments/test_migration.py), [apps/payments/tests.py](../apps/payments/tests.py).

### C17: restrict trip tracking, publish authorized locations and provide mock ETA

Commit: `963454a`. System check: passed. Migration consistency: passed. Suite: 80 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.coveragerc](../.coveragerc), [.env.example](../.env.example), [.github/workflows/django.yml](../.github/workflows/django.yml), [README.md](../README.md), [apps/booking/consumers.py](../apps/booking/consumers.py), [apps/booking/migrations/0006_transportrequest_pickup_latitude_and_more.py](../apps/booking/migrations/0006_transportrequest_pickup_latitude_and_more.py), [apps/booking/models.py](../apps/booking/models.py), [apps/booking/serializers.py](../apps/booking/serializers.py), [apps/booking/test_realtime.py](../apps/booking/test_realtime.py), [apps/booking/views.py](../apps/booking/views.py), [apps/clinics/migrations/0004_clinic_latitude_clinic_longitude.py](../apps/clinics/migrations/0004_clinic_latitude_clinic_longitude.py), [apps/clinics/models.py](../apps/clinics/models.py), [apps/clinics/serializers.py](../apps/clinics/serializers.py), [apps/payments/test_migration.py](../apps/payments/test_migration.py), [apps/tracking/__init__.py](../apps/tracking/__init__.py), [apps/tracking/management/__init__.py](../apps/tracking/management/__init__.py), [apps/tracking/management/commands/__init__.py](../apps/tracking/management/commands/__init__.py), [apps/tracking/management/commands/purge_locations.py](../apps/tracking/management/commands/purge_locations.py), [apps/tracking/migrations/0001_initial.py](../apps/tracking/migrations/0001_initial.py), [apps/tracking/migrations/__init__.py](../apps/tracking/migrations/__init__.py), [apps/tracking/models.py](../apps/tracking/models.py), [apps/tracking/providers.py](../apps/tracking/providers.py), [apps/tracking/serializers.py](../apps/tracking/serializers.py), [apps/tracking/services.py](../apps/tracking/services.py), [apps/tracking/tests.py](../apps/tracking/tests.py), [docs/PetCareCenter.postman_collection.json](../docs/PetCareCenter.postman_collection.json), [docs/openapi.yaml](../docs/openapi.yaml), [settings/settings.py](../settings/settings.py).

Test files added/updated: [apps/booking/test_realtime.py](../apps/booking/test_realtime.py), [apps/payments/test_migration.py](../apps/payments/test_migration.py), [apps/tracking/tests.py](../apps/tracking/tests.py).

### C18: add prescription-aware pharmacy orders with atomic stock and payments

Commit: `5bb8c79`. System check: passed. Migration consistency: passed. Suite: 88 tests reported, OK (PostgreSQL-only tests skipped locally).

Changed files: [.coveragerc](../.coveragerc), [.github/workflows/django.yml](../.github/workflows/django.yml), [README.md](../README.md), [apps/clinics/management/commands/seed_demo.py](../apps/clinics/management/commands/seed_demo.py), [apps/payments/migrations/0002_remove_payment_payment_exactly_one_target.py](../apps/payments/migrations/0002_remove_payment_payment_exactly_one_target.py), [apps/payments/migrations/0003_payment_order_payment_payment_exactly_one_target_and_more.py](../apps/payments/migrations/0003_payment_order_payment_payment_exactly_one_target_and_more.py), [apps/payments/models.py](../apps/payments/models.py), [apps/payments/serializers.py](../apps/payments/serializers.py), [apps/payments/services.py](../apps/payments/services.py), [apps/payments/views.py](../apps/payments/views.py), [apps/pharmacy/__init__.py](../apps/pharmacy/__init__.py), [apps/pharmacy/migrations/0001_initial.py](../apps/pharmacy/migrations/0001_initial.py), [apps/pharmacy/migrations/__init__.py](../apps/pharmacy/migrations/__init__.py), [apps/pharmacy/models.py](../apps/pharmacy/models.py), [apps/pharmacy/serializers.py](../apps/pharmacy/serializers.py), [apps/pharmacy/services.py](../apps/pharmacy/services.py), [apps/pharmacy/test_concurrency.py](../apps/pharmacy/test_concurrency.py), [apps/pharmacy/tests.py](../apps/pharmacy/tests.py), [apps/pharmacy/urls.py](../apps/pharmacy/urls.py), [apps/pharmacy/views.py](../apps/pharmacy/views.py), [docs/PetCareCenter.postman_collection.json](../docs/PetCareCenter.postman_collection.json), [docs/openapi.yaml](../docs/openapi.yaml), [settings/settings.py](../settings/settings.py), [settings/urls.py](../settings/urls.py).

Test files added/updated: [apps/pharmacy/test_concurrency.py](../apps/pharmacy/test_concurrency.py), [apps/pharmacy/tests.py](../apps/pharmacy/tests.py).

## Decisions and remaining work

The README Decisions section records status mappings, privacy responses, role priority, opening-hour semantics, mock-provider behavior, cancellation/refund rules, geodata retention and pharmacy reservation rules.

Operational work remaining: provision the chosen Render account, durable photo storage, PM/sponsor scope-change signatures, merchant onboarding and production implementation/reconciliation for real payment/routing provider scaffolds. Optional driver suggestions are not implemented; manual assignment remains. These are not represented as deployed or live integrations.

Known limits: legacy prices use service price at migration time; merged legacy transport states cannot recover their original distinction without a backup; free Render PostgreSQL expires after 30 days; local photos are ephemeral on free hosting; mock routing is straight-line only; DRF throttling is best effort under concurrency. No card processing, teleconsultations, MFA, social login, frontend or generated medical advice is included.
