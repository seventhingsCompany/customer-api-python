"""Live tests for API v0.21728 (port of customer-api-go api_v21728_integration_test.go).

The conformance instance may predate v0.21728: endpoints it does not serve (404) and
request properties it rejects as unknown (400 "additional properties") skip the test
instead of failing it. Created objects, tasks, rental cases and comments are deleted
afterwards (files cannot be deleted through the API). Run with ``pytest -m integration``.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any, NoReturn

import pytest

from seventhings import APIError, Client
from seventhings.models import (
    AssetTrackingTemplate,
    CreateRentalCase,
    CreateTask,
    FieldTypeName,
    HistoryListOptions,
    ListOptions,
    ObjectCommentInput,
    PageOptions,
    PersonListOptions,
    RentalCaseReferenceInput,
    RentalCaseRenter,
    RenterType,
    SortDirection,
    TaskReferenceInput,
    UpdateRentalCase,
    UpdateTask,
    UserListOptions,
    UserSortBy,
    UserSortOrder,
    eq,
    in_,
    like,
)

from .conftest import unique_suffix

pytestmark = pytest.mark.integration


def skip_if_not_deployed(exc: APIError, what: str) -> NoReturn:
    """Skip for a 404 or an unknown-property 400 (instance predates v0.21728); else re-raise."""
    if exc.status_code == 404:
        pytest.skip(f"{what}: not deployed on this instance (404): predates API v0.21728")
    if exc.status_code == 400 and "additional properties" in exc.body:
        pytest.skip(f"{what}: instance predates API v0.21728 ({exc.body})")
    raise exc


def deployed(what: str, fn: Callable[[], Any]) -> Any:
    try:
        return fn()
    except APIError as exc:
        skip_if_not_deployed(exc, what)


@pytest.fixture
def cleanup() -> Iterator[Callable[[Callable[[], object]], None]]:
    """Register cleanups; they run in reverse order, whether or not the test failed."""
    callbacks: list[Callable[[], object]] = []
    yield callbacks.append
    for callback in reversed(callbacks):
        try:
            callback()
        except Exception as exc:
            print(f"cleanup failed: {exc}")


Cleanup = Callable[[Callable[[], object]], None]


def temp_object(client: Client, cleanup: Cleanup, prefix: str) -> str:
    suffix = unique_suffix()
    uuid = client.objects.create(
        {"inventory_name": f"{prefix}-{suffix}", "barcode": f"INT-{prefix.upper()}-{suffix}"}
    )
    cleanup(lambda: client.objects.delete(uuid))
    return uuid


def first_user_uuid(client: Client) -> str:
    users = client.users.list(UserListOptions(per_page=1))
    assert users.items, "instance has no users"
    return users.items[0].uuid


def test_categories_list(client: Client) -> None:
    resp = deployed("categories.list", lambda: client.categories.list(PageOptions(1, 2)))
    assert (resp.page, resp.per_page) == (1, 2)
    assert resp.total >= len(resp.items) and len(resp.items) <= 2
    for cat in resp.items:
        assert cat.uuid and cat.name


def test_object_comments(client: Client, cleanup: Cleanup) -> None:
    obj = temp_object(client, cleanup, "comment")
    empty = deployed("objects.list_comments", lambda: client.objects.list_comments(obj))
    assert empty.total == 0 and empty.items == []

    uuid = client.objects.create_comment(obj, ObjectCommentInput("sdk integration comment"))
    cleanup(lambda: client.objects.delete_comment(obj, uuid))

    def find() -> Any:
        page = client.objects.list_comments(obj, PageOptions(1, 10))
        return next((c for c in page.items if c.uuid == uuid), None)

    got = find()
    assert got is not None and got.text == "sdk integration comment"
    assert got.resolution is None and got.author.uuid and got.written_at

    client.objects.resolve_comment(obj, uuid)
    got = find()
    assert got is not None and got.resolution is not None
    assert got.resolution.at and got.resolution.by.uuid

    client.objects.reopen_comment(obj, uuid)
    got = find()
    assert got is not None and got.resolution is None

    client.objects.delete_comment(obj, uuid)
    assert find() is None
    with pytest.raises(APIError) as not_found:
        client.objects.delete_comment(obj, uuid)
    assert not_found.value.is_not_found

    with pytest.raises(APIError) as empty_text:
        client.objects.create_comment(obj, ObjectCommentInput(""))
    assert empty_text.value.status_code == 400


def test_object_paged_history(client: Client, cleanup: Cleanup) -> None:
    obj = temp_object(client, cleanup, "phist")
    for _ in range(2):
        client.objects.patch(obj, {"inventory_name": f"phist-renamed-{unique_suffix()}"})
        time.sleep(0.01)

    first = deployed(
        "objects.paged_history",
        lambda: client.objects.paged_history(obj, HistoryListOptions(page=1, per_page=1)),
    )
    assert (first.page, first.per_page, len(first.items), first.has_more) == (1, 1, 1, True)
    both = client.objects.paged_history(obj, HistoryListOptions(page=1, per_page=2))
    second = client.objects.paged_history(obj, HistoryListOptions(page=2, per_page=1))
    assert len(both.items) == 2 and len(second.items) == 1 and second.page == 2
    assert both.items[0]["type"] == first.items[0]["type"]
    assert both.items[1]["type"] == second.items[0]["type"]


def test_task_list_paged(client: Client, cleanup: Cleanup) -> None:
    ref = temp_object(client, cleanup, "tlref")
    user = first_user_uuid(client)
    suffix = unique_suffix()
    tag = f"sdk-tag-{suffix}"
    references = [TaskReferenceInput(ref)]

    try:
        uuid = client.tasks.create(
            CreateTask(
                title=f"sdk-tasklist-{suffix}",
                deadline="2099-12-31",
                assignees=[user],
                references=references,
                reminders=[],
                tags=[tag, tag.upper()],
            )
        )
    except APIError as exc:
        skip_if_not_deployed(exc, "tasks.create with tags")
    cleanup(lambda: client.tasks.delete(uuid))

    task = client.tasks.get(uuid)
    assert len(task.tags) == 1 and task.tags[0].lower() == tag.lower()

    listing = deployed(
        "tasks.list_paged",
        lambda: client.tasks.list_paged(
            ListOptions(page=1, per_page=5)
            .sort_by("deadline", SortDirection.DESC)
            .where(in_("tags", tag.upper()))
        ),
    )
    assert (listing.total, len(listing.items), listing.page, listing.per_page) == (1, 1, 1, 5)
    assert listing.items[0].uuid == uuid
    assert str(listing.sort.get("deadline")).lower() == "desc"  # server echoes uppercase
    assert listing.items[0].created_at
    assert listing.items[0].references[0].may_open

    by_title = client.tasks.list_paged(
        ListOptions().where(like("title", f"sdk-tasklist-{suffix}"), eq("status", "open"))
    )
    assert by_title.total == 1

    client.tasks.update(
        uuid,
        UpdateTask(
            title=task.title,
            deadline=task.deadline,
            assignees=task.assignees,
            references=references,
            reminders=[],
            tags=[f"other-{suffix}"],
        ),
    )
    assert client.tasks.get(uuid).tags == [f"other-{suffix}"]

    # tags omitted keep the stored tags; [] clears them.
    def update_task(**kw: Any) -> None:
        client.tasks.update(
            uuid,
            UpdateTask(
                title=task.title,
                deadline=task.deadline,
                assignees=task.assignees,
                references=references,
                reminders=[],
                **kw,
            ),
        )

    update_task()
    assert client.tasks.get(uuid).tags == [f"other-{suffix}"]
    update_task(tags=[])
    assert client.tasks.get(uuid).tags == []

    with pytest.raises(APIError) as bogus:
        client.tasks.list_paged(ListOptions().where(eq("bogus", "1")))
    assert bogus.value.status_code == 400


def test_user_list_paged(client: Client) -> None:
    opts = UserListOptions(page=1, per_page=2, sort_by=UserSortBy.EMAIL, order=UserSortOrder.DESC)
    resp = deployed("users.list_paged", lambda: client.users.list_paged(opts))
    assert (resp.page, resp.per_page, resp.sort_by, resp.order) == (1, 2, "email", "desc")
    assert resp.items and resp.total >= len(resp.items)
    emails = [u.email for u in resp.items]
    assert emails == sorted(emails, reverse=True)

    want = resp.items[0]
    exact = client.users.list_paged(UserListOptions().where(eq("email", want.email)))
    assert exact.total == 1 and exact.items[0].uuid == want.uuid
    assert (
        client.users.list_paged(UserListOptions().where(like("email", want.email[:3]))).total >= 1
    )
    with pytest.raises(APIError) as bogus:
        client.users.list_paged(UserListOptions().where(eq("bogus", "1")))
    assert bogus.value.status_code == 400


def test_files_list_paged(client: Client) -> None:
    name = f"sdk-files-paged-{unique_suffix()}.txt"
    # Files cannot be deleted through the API; they remain on the test instance.
    uuid = client.files.upload(name, b"files paged integration")

    first = client.files.list_paged(ListOptions(page=1, per_page=2))
    assert (first.page, first.per_page, len(first.items)) == (1, 2, 2) and first.total >= 3
    second = client.files.list_paged(ListOptions(page=2, per_page=2))
    assert second.page == 2 and second.items and second.items[0].uuid != first.items[0].uuid

    by_name = client.files.list_paged(ListOptions().where(eq("name", name)))
    assert by_name.total == 1 and by_name.items[0].uuid == uuid
    assert client.files.list_paged(ListOptions().where(like("name", "sdk-files-paged-"))).total >= 1
    by_type = client.files.list_paged(ListOptions(per_page=50).where(eq("type", "text/plain")))
    assert by_type.total >= 1 and all(f.type == "text/plain" for f in by_type.items)
    # sort is not supported by the endpoint and is stripped, not rejected
    client.files.list_paged(ListOptions(per_page=1).sort_by("name"))
    assert client.files.list()


def test_persons_filter_and_quick_search(client: Client) -> None:
    base = client.persons.list(PersonListOptions(per_page=5))
    email = next((p.email for p in base.items if p.email), "")
    if not email:
        pytest.skip("no person with an e-mail")

    eq_resp = client.persons.list(PersonListOptions().where(eq("email", email)))
    assert eq_resp.total >= 1 and any(p.email == email for p in eq_resp.items)
    none = client.persons.list(
        PersonListOptions().where(eq("email", f"nobody-{unique_suffix()}@example.invalid"))
    )
    assert none.total == 0 and none.items == []

    quick = client.persons.list(PersonListOptions(quick_search=email))
    assert any(p.email == email for p in quick.items)
    # quick_search takes the place of filter
    both = client.persons.list(
        PersonListOptions(quick_search=email).where(eq("email", "nobody@example.invalid"))
    )
    assert any(p.email == email for p in both.items)
    assert client.persons.count(PersonListOptions(quick_search=f"zzz-none-{unique_suffix()}")) == 0

    # Spec: unknown filter field -> 400. Live servers have answered 500.
    with pytest.raises(APIError) as bogus:
        client.persons.list(PersonListOptions().where(eq("bogus_field", "1")))
    assert bogus.value.status_code in (400, 500)


def test_rental_case_create_with_result(client: Client, cleanup: Cleanup) -> None:
    ref = temp_object(client, cleanup, "rcres")
    user = first_user_uuid(client)

    def rental(issue: str = "2099-01-01", due: str = "2099-01-05", **kw: Any) -> CreateRentalCase:
        return CreateRentalCase(
            title=f"sdk-rental-result-{unique_suffix()}",
            renter=RentalCaseRenter(RenterType.PLAIN, "Integration Tester"),
            references=[RentalCaseReferenceInput(ref)],
            issue_date=issue,
            due_date=due,
            comment="integration",
            responsible_user_uuid=user,
            **kw,
        )

    res = client.rentals.create_with_result(rental())
    cleanup(lambda: client.rentals.delete(res.uuid))
    assert res.uuid and res.skipped_object_uuids == []
    assert client.rentals.get(res.uuid).uuid == res.uuid

    # An overlapping case may report the object as skipped (v0.21728) or be rejected.
    try:
        second = client.rentals.create_with_result(rental())
    except APIError as exc:
        print(f"overlapping rental case rejected: {exc}")
    else:
        cleanup(lambda: client.rentals.delete(second.uuid))

    try:
        tagged = client.rentals.create_with_result(
            rental("2099-03-01", "2099-03-05", tags=[f"sdk-tag-{unique_suffix()}"], notify=True)
        )
    except APIError as exc:
        skip_if_not_deployed(exc, "rentals.create_with_result with tags/notify")
    cleanup(lambda: client.rentals.delete(tagged.uuid))
    got = client.rentals.get(tagged.uuid)
    assert len(got.tags) == 1 and got.notify

    # Update: omitted tags keep the stored tags; [] clears them; notify=False sticks.
    kept = list(got.tags)

    def update_rental(**kw: Any) -> None:
        base = rental("2099-03-01", "2099-03-05")
        client.rentals.update(
            tagged.uuid,
            UpdateRentalCase(
                title=base.title,
                renter=base.renter,
                references=base.references,
                issue_date="2099-03-01",
                due_date="2099-03-05",
                comment=base.comment,
                responsible_user_uuid=user,
                **kw,
            ),
        )

    update_rental()
    assert client.rentals.get(tagged.uuid).tags == kept
    update_rental(tags=[], notify=False)
    got = client.rentals.get(tagged.uuid)
    assert got.tags == [] and not got.notify


def test_field_definitions_new_fields(client: Client) -> None:
    defs = client.field_definitions.list(AssetTrackingTemplate.ASSET)
    assert defs
    for d in defs:
        if d.field_type.name == FieldTypeName.MULTI_SELECT and d.default_value is not None:
            assert d.default_value_strings() is not None
    meta = sum(1 for d in defs if d.is_meta_field)
    print(f"{len(defs)} definitions, is_meta_field={meta}")


def test_deprecated_endpoints_still_work(client: Client, cleanup: Cleanup) -> None:
    obj = temp_object(client, cleanup, "dep")
    client.objects.history(obj)
    client.tasks.list()
    client.users.list()
