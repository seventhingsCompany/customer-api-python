# CLAUDE.md

Python SDK for the seventhings Customer API. It is a port of the Go SDK (`../customer-api-go`, the reference implementation) and keeps parity with it and with the PHP SDK (`../customer-api-php`). When the SDKs disagree, Go wins.

## Commands

```sh
uv run pytest                          # unit tests (integration tests are deselected by default)
uv run ruff check . && uv run ruff format --check .
uv run mypy                            # strict; covers src, tests, examples, scripts
uv run python scripts/unasync.py       # regenerate the sync client (use --check in CI)
scripts/run-integration.sh [pytest args]   # live tests; needs .env (see .env.example)
```

## Layout

- `src/seventhings/_operations.py`: one builder per endpoint. Each returns an `Operation` (method, path, query, body, accept, auth flag, response parser) and does no I/O. Request shapes and decoding live **only** here.
- `src/seventhings/_async/client.py`: `AsyncClient` plus the `Async*Service` classes that run those operations. This is the **source** file.
- `src/seventhings/_sync/client.py`: **generated** by `scripts/unasync.py`. Never edit it by hand.
- `src/seventhings/_transport.py`: `Operation`, `Response`, URL, header and error handling.
- `src/seventhings/models/`: frozen dataclasses with lenient `from_dict`/`to_dict`, `str` enums, `ListOptions` query encoders, and `Fields`.
- `tests/unit/`: the `h` fixture (`conftest.py`) runs every test against both the sync and the async client using `httpx.MockTransport`. `test_parity.py` maps every Go method to its Python counterpart and checks that sync and async signatures match.

## Adding an endpoint

1. Add a builder to `_operations.py`.
2. Add the method to the matching service in `_async/client.py`.
3. Run `scripts/unasync.py`.
4. Add unit tests using the `h` fixture, and add the Go method to `GO_PARITY`.

## API quirks the code relies on (don't "fix" them)

**Created IDs**
- New resources return their UUID in the `Location` header.
- Files and catalog items use `Location-UUID` (falling back to `Location`); hub orders return an integer in `Location-Id`.

**Response shapes**
- Lists come back as `{items}` for objects, rooms, locations, files, rentals and the hub.
- Catalog items use a `{items, page, per_page, total, sort}` envelope; `sort` is `[]` (not `{}`) when empty.
- Tasks, field definitions and report templates come back as bare arrays.
- Users, persons and history use full page envelopes.
- API v0.21728: categories, object comments, files (paged) and the task list use `{items, page, per_page, total}` (task list adds `sort`, which is `[]` or `{}`); paged object history uses `{items, page, per_page, has_more}`; `user-list` has the `users` envelope.

**Rooms and locations**
- Records are flat field maps and are returned as-is (no `{uuid, fields}` unwrapping since Go v1.5.0).
- Their `patch` returns the record, or `None` if the body is empty. Every other `patch` returns `None`.

**Persons**
- `create` wraps the body in `{"fields": ...}`, but `patch` does not.
- Records are flat; the UUID comes from `person_uuid` only (no `uuid` fallback, no envelope unwrapping).

**Circularity Hub**
- `suggest_*` answers `[]` when there are no suggestions; the SDK returns `None`.

**Rental cases**
- `create`/`update` raise `RentalCaseRenterRequiredError` before any request when `renter` is None: the spec marks it optional, but the server returns 500 without it.
- `is_full_day`, `issue_at` and `due_at` are sent only when set.
- `create` and `create_with_result` read the UUID from `Location-UUID`, falling back to `Location`. `create_with_result` never returns `skipped_object_uuids=None`; an empty or unreadable 201 body gives `[]`.

**Tasks**
- `reminders=None` is omitted from the body; `[]` is sent and disables reminders.
- `tags` are omitted when None or empty on create. On update (tasks and rental cases) `None` is omitted and `[]` is sent to clear. Go sends `null` for nil; Python omits it because servers older than v0.21728 reject unknown properties (400 "additional properties") and the API treats null as "keep".
- `tasks.list_paged` sends sort keys alphabetically and the directions lowercase; `files.list_paged` strips sort entirely.

**Rate limiting**
- Every request (auth, uploads and downloads included) goes through the client's limiter: 200/min by default, `rate_limit=0` disables it. The unit-test harness disables it.

**Query strings**
- Brackets are sent literally; only values are escaped (`quote_plus`).
- `like`, `not_like`, `in` and `nin` use the `[]` array form.

**Headers**
- `Content-Type: application/json` is sent only when there is a body (archive and unarchive send none).
- Raw downloads and multipart uploads send no `Accept: application/json`; report creation sends `Accept: application/pdf`.
- Ping and `POST auth_token` never send `Authorization`.

**SSO login**
- Uses `grant_type=sso_auth_code` and `provider_name`. The PHP SDK's `sso`/`provider` is wrong.

**API v0.21728 (names mirror Go)**
- `categories.list`, `objects.{list,create,delete,resolve,reopen}_comment(s)`, `objects.paged_history`, `tasks.list_paged`, `users.list_paged`, `files.list_paged`, `rentals.create_with_result`. `objects.history`, `tasks.list` and `users.list` are deprecated (docstring only; no runtime warnings).
- Filters go through `_encode_filters` in `models/list_options.py` (`ListOptions`, `UserListOptions`, `PersonListOptions`). `ListOptions.encode` sorts the sort keys.
- Comment create/resolve/reopen: `PUT .../resolution` sends no body.
- `PersonListOptions.quick_search` makes the server ignore `filters`.
- `SortMap` in Go is a plain `dict[str, str]` here (`[]` decodes to `{}`).

**Live instance (observed 2026-12-19, sdk-conformance-test)**
- It predates v0.21728: `/categories`, `/object/{uuid}/comments`, `/object/{uuid}/paged-history`, `/user-list` answer 404; `tags`/`notify` in request bodies answer 400 "additional properties". `tests/integration/test_live_v21728.py` skips on those (`skip_if_not_deployed`); the skipped shapes are unverified against a live server. Re-run `scripts/run-integration.sh` after the instance is upgraded.
- `GET /files` honours `page`, `per_page` and `filter`; `GET /persons` honours `filter` and `quick_search`. An unknown persons filter field answers 500, not 400.
