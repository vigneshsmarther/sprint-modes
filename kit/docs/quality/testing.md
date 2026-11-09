# Testing Strategy

Every acceptance criterion (AC-xx.y) in `docs/modules/` has at least one automated test that checks **exact values**. Per-folder test rules: `backend/tests/AGENTS.md`.

## Backend (Laravel, Pest)
| Type | Location | What |
|---|---|---|
| Feature | `tests/Feature/<Module>/` | One file per feature (`F27CreateBookingTest.php`); each test name starts with its AC id: `it('AC-27.2 only one of two parallel requests gets the last table')` |
| Unit | `tests/Unit/` | Services and pure logic listed under "Extra tests" in each module |

- Database: MySQL test database (`eatspot_test`), `RefreshDatabase`. Not SQLite — distance and locking queries must run on MySQL.
- Local MySQL server: the **MySQL 8.4 test server on `127.0.0.1:3307`** (same major version as CI and production) for both `eatspot` and `eatspot_test`. If it isn't running, start it with `powershell -File C:\Users\intel\mysql84-test\start.ps1`. **Never stop it** — it is shared with another project. Credentials live only in `backend/.env`.
- External services are always faked: `SmsSender` → fake, `PushSender` → fake, Stripe → Cashier with mocked HTTP responses / stored webhook payload fixtures. No test calls the internet.
- Time: freeze with `$this->travelTo()`; always set an explicit time zone in tests that involve restaurant local time.
- Data: model factories for every model; tests build only the data they need.
- Admin tests (`tests/Feature/Admin/`): call `$this->withoutVite()` (no asset build needed); shared helpers (`s07AdminCode()`, `s07AdminPassword()`) live in `tests/Support/AdminAuth.php`; use one TOTP per test (a code works once per 30 seconds window); use the `admin()` and `withTwoFactor()` factory states.

## Flutter apps
| Type | What |
|---|---|
| Unit | Models (JSON parsing), repositories with a mocked Dio, Riverpod providers, cart logic, Spin to Pay picker |
| Widget | Each screen's four states (loading / empty / error / content) and key interactions |
| Integration | Not in first release (manual QA on devices instead) |

## Test data (seed)
`php artisan db:seed --class=DemoSeeder` (local and staging only, never production):
- 4 plans (BR-16), global cuisines and categories, default settings, legal pages.
- 1 admin (`admin@example.test`, 2FA secret printed in the console).
- 12 Live restaurants (6 Sydney, 6 Melbourne) + 1 Perth (time-zone checks) + 1 PendingApproval + 1 Expired, each with tables, hours, menu items.
- 20 customers with bookings and orders in every status, reviews and complaints.

## External services in test mode
| Service | Local / testing | Staging |
|---|---|---|
| Stripe | Test keys; `stripe listen --forward-to localhost/stripe/webhook`; test cards (4242…, 3-D Secure, declined) | Test keys |
| SMS | `LogSmsSender` writes the code to `storage/logs` | ClickSend, low volume |
| Push | Fake sender | FCM dev project |
| Maps | Dev key restricted to debug apps | Staging key |

## Commands (run before every Report)
```
# backend/
php artisan test --parallel
vendor/bin/pint --test
vendor/bin/phpstan analyse
composer audit

# restaurant_app/ and customer_app/
flutter analyze
flutter test
```
While working, run only the related tests (`php artisan test --filter=F27`); run the full set once at the end with `--parallel` (S25: one process per CPU core, each on its own database `eatspot_test_test_N`, made and migrated by Laravel; 3529 tests in about 3.5 min instead of 8.5 min on the dev PC).

**Flutter sprint review (from W3a):** the tester runs a scoped set on the pinned Flutter 3.44.1: format, analyze, goldens of the changed screens, the sprint's test files plus every test file that imports a changed `lib/` file, and at most 4 mutations. The full non-golden suite runs in CI (`customer-app.yml` / `restaurant-app.yml`, started by hand on the sprint branch); a CI failure is fixed before the merge.

**Backend sprint review (from S26):** the tester runs Pint, PHPStan and a scoped `php artisan test --parallel` set: the sprint's test files plus every test file that names a changed `app/` class, route or config key, and at most 4 mutations. The full suite runs in CI (`backend.yml`, started by hand on the sprint branch); a CI failure is fixed before the merge.

## CI (GitHub Actions)
- `.github/workflows/backend.yml`: one job on `ubuntu-24.04` with a MySQL 8.4 service (`--tmpfs`), database `eatspot_test`. Steps: `composer install`, Pint `--test`, PHPStan, `composer audit`, `php artisan test --parallel`.
- Runs on `push` to `main` (paths `backend/**` and the workflow file) and by hand: `gh workflow run backend.yml --ref sprint/SNN-name`. With `-f coverage=true` it also runs `php artisan test --coverage` (PCOV), about once a week.
- Budget rules (triggers, `timeout-minutes: 15`, concurrency, no macOS / Windows / cron): `docs/sprints/README.md` -> "CI budget". The test `backend/tests/Unit/Foundation/CiWorkflowTest.php` fails if the workflow breaks them.
- `restaurant-app.yml` and `customer-app.yml` are added by the first Flutter scaffold sprint of each app (P3, P5).

## Targets
- All AC tests pass; no skipped tests without a reason in the sprint Report.
- PHPStan level 6 (raise later), zero errors. `flutter analyze`: zero issues.
- Services in `app/Services`: aim for 80% line coverage (measured in CI with PCOV).
- Performance with seed data at target scale (200 restaurants, 10k customers): list/search endpoints p95 < 500 ms, slot endpoint p95 < 300 ms on the staging server.

## Manual QA (end of each app phase)
Real Android and iPhone devices: login with OTP, each main flow, push received, deep link from push, location denied, offline/retry screens, small and large phone sizes.
