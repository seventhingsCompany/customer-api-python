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
- `tags` are omitted when None or empty on create. On update (tasks and rental cases) `None` is omitted and `[]` is sent to clear. Never send `null` (Go agrees): servers older than v0.21728 reject a `tags` key (400 "additional properties"), and the API treats omitted as "keep".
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
- The instance runs v0.21728 since 2026-12-19; all new endpoints, `tags`/`notify`, `may_open`, `is_meta_field` and the CATEGORY field type are verified live (no MULTI_SELECT field exists there yet). `skip_if_not_deployed` in `tests/integration/test_live_v21728.py` stays so the suite still runs against older instances (404, or 400 "additional properties").
- Task-list sort: the server accepts only lowercase `asc`/`desc` (uppercase answers 400) but echoes `sort` in UPPERCASE (`{"deadline": "DESC"}`); compare case-insensitively. The SDK already sends lowercase.
- Overlapping rental creation answers 400 "Rental case references are not available", not 201 with `skipped_object_uuids`.
- Update with `tags` omitted keeps the stored tags; `tags=[]` clears them (tasks, rental cases); `notify=False` on rental update sticks.
- `GET /files` honours `page`, `per_page` and `filter`; `GET /persons` honours `filter` and `quick_search`. An unknown persons filter field answers 500, not 400.

### SDK v1.7.0 notes (keep in sync across the four SDKs)

- `UpdateRentalCase` status: omitted keeps the stored one. Allowed: confirmed after requested/rejected; borrowed after confirmed/pickup_overdue; rejected after requested/confirmed/pickup_overdue; completed after borrowed/return_overdue; requested from any. Others answer 400. New rental cases always start as requested, so create has no status.
- Task updates: an empty attachment list clears the files, an omitted one keeps them. A task reference sent without a status is read as open, so pass the stored one back.
- `/persons` ignores `sort_by`/`order`; the SDK sends `sort[field]=ASC|DESC`. The response has `sort`, not `sort_by`/`order`.
- `/users` ignores filters, `/user-list` honours them, so iterating all users uses `/user-list`.
- `python3 contract/check.py` must pass. `contract/check.py` and `contract/api.json` are the same file in all four SDKs.
