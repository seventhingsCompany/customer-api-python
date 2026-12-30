"""API v0.21728 additions (Go parity: customer-api-go client/api_v21728_test.go)."""

from __future__ import annotations

import pytest

from seventhings import APIError, DecodeError, RentalCaseRenterRequiredError
from seventhings.models import (
    CreateRentalCase,
    CreateTask,
    FieldDefinition,
    FieldTypeName,
    HistoryListOptions,
    ListOptions,
    ObjectCommentInput,
    PageOptions,
    PersonListOptions,
    RentalCase,
    RentalCaseRenter,
    RenterType,
    SortDirection,
    Task,
    TaskReference,
    UpdateRentalCase,
    UpdateTask,
    UserListOptions,
    UserSortBy,
    UserSortOrder,
    eq,
    in_,
    like,
)
from seventhings.models.comments import ObjectComment
from seventhings.models.rentals import RentalCaseReference

from .conftest import Harness

TASK = {
    "uuid": "t-1",
    "title": "Check",
    "status": "open",
    "assignees": [],
    "author": "u",
    "tags": ["a", "b"],
    "created_at": "2026-01-01T00:00:00Z",
    "references": [
        {"type": "asset", "uuid": "o", "name": "n", "id": 1, "status": "open", "may_open": True}
    ],
}


def test_categories_list(h: Harness) -> None:
    h.respond(
        json_body={
            "items": [{"uuid": "c-1", "id": 4, "name": "Laptops", "position": 2}],
            "page": 2,
            "per_page": 5,
            "total": 9,
        }
    )
    resp = h.call(lambda c: c.categories.list(PageOptions(page=2, per_page=5)))
    assert (h.path(), h.query()) == ("/categories", "page=2&per_page=5")
    assert (resp.page, resp.per_page, resp.total) == (2, 5, 9)
    cat = resp.items[0]
    assert (cat.uuid, cat.id, cat.name, cat.position) == ("c-1", 4, "Laptops", 2)


def test_categories_list_without_options(h: Harness) -> None:
    h.respond(json_body={"items": [], "page": 1, "per_page": 50, "total": 0})
    assert h.call(lambda c: c.categories.list()).items == []
    assert h.query() == ""


def test_object_comments_list(h: Harness) -> None:
    h.respond(
        json_body={
            "items": [
                {
                    "uuid": "c-1",
                    "text": "hi",
                    "written_at": "2026-01-01T00:00:00Z",
                    "author": {"uuid": "u-1", "name": None},
                    "resolution": {
                        "at": "2026-01-02T00:00:00Z",
                        "by": {"uuid": "u-2", "name": "Ann"},
                    },
                },
                {
                    "uuid": "c-2",
                    "text": "open",
                    "written_at": "x",
                    "author": {"uuid": "u-1", "name": "Bob"},
                    "resolution": None,
                },
            ],
            "page": 1,
            "per_page": 10,
            "total": 2,
        }
    )
    resp = h.call(lambda c: c.objects.list_comments("o/1", PageOptions(page=1, per_page=10)))
    assert (h.path(), h.query()) == ("/object/o%2F1/comments", "page=1&per_page=10")
    assert resp.total == 2
    resolved, open_ = resp.items
    assert resolved.author.name is None and resolved.author.uuid == "u-1"
    assert resolved.resolution is not None
    assert (resolved.resolution.at, resolved.resolution.by.name) == ("2026-01-02T00:00:00Z", "Ann")
    assert open_.resolution is None


def test_object_comment_from_dict_is_lenient() -> None:
    c = ObjectComment.from_dict({"uuid": "c"})
    assert c.text == "" and c.author.name is None and c.resolution is None


def test_object_comment_create_prefers_location_uuid(h: Harness) -> None:
    h.respond(201, headers={"Location-UUID": "c-1", "Location": "/x/other"})
    h.respond(201, headers={"Location": "/customer-api/v1/object/o/comments/c-2"})
    assert h.call(lambda c: c.objects.create_comment("o", ObjectCommentInput("hello"))) == "c-1"
    assert h.call(lambda c: c.objects.create_comment("o", ObjectCommentInput("hello"))) == "c-2"
    assert (h.requests[0].method, h.path(0)) == ("POST", "/object/o/comments")
    assert h.body(0) == {"text": "hello"}


def test_object_comment_create_without_location_fails(h: Harness) -> None:
    h.respond(201)
    with pytest.raises(DecodeError):
        h.call(lambda c: c.objects.create_comment("o", ObjectCommentInput("x")))


def test_object_comment_empty_text_is_400(h: Harness) -> None:
    h.respond(400, json_body={"message": "bad"})
    with pytest.raises(APIError) as info:
        h.call(lambda c: c.objects.create_comment("o", ObjectCommentInput("")))
    assert info.value.status_code == 400


def test_object_comment_delete_resolve_reopen(h: Harness) -> None:
    h.call(lambda c: c.objects.delete_comment("o", "c"))
    h.call(lambda c: c.objects.resolve_comment("o", "c"))
    h.call(lambda c: c.objects.reopen_comment("o", "c"))
    assert [(r.method, h.path(i)) for i, r in enumerate(h.requests)] == [
        ("DELETE", "/object/o/comments/c"),
        ("PUT", "/object/o/comments/c/resolution"),
        ("DELETE", "/object/o/comments/c/resolution"),
    ]
    assert all(r.content == b"" for r in h.requests)
    assert "content-type" not in h.requests[1].headers


def test_object_paged_history(h: Harness) -> None:
    h.respond(json_body={"items": [{"type": "asset"}], "page": 2, "per_page": 1, "has_more": True})
    resp = h.call(lambda c: c.objects.paged_history("o", HistoryListOptions(page=2, per_page=1)))
    assert (h.path(), h.query()) == ("/object/o/paged-history", "page=2&per_page=1")
    assert resp.items == [{"type": "asset"}]
    assert (resp.page, resp.per_page, resp.has_more) == (2, 1, True)


def test_object_history_still_uses_deprecated_endpoint(h: Harness) -> None:
    h.respond(json_body={"items": [], "page": 1, "per_page": 50, "total": 0})
    h.call(lambda c: c.objects.history("o"))
    assert h.path() == "/object/o/history"


def test_task_list_paged(h: Harness) -> None:
    h.respond(
        json_body={
            "items": [TASK],
            "page": 1,
            "per_page": 5,
            "total": 1,
            "sort": {"deadline": "desc"},
        }
    )
    opts = (
        ListOptions(page=1, per_page=5)
        .sort_by("title", SortDirection.ASC)
        .sort_by("deadline", SortDirection.DESC)
        .where(in_("tags", "Summer festival"), eq("status", "open"))
    )
    resp = h.call(lambda c: c.tasks.list_paged(opts))
    assert h.path() == "/task-management/task-list"
    assert h.query() == (
        "page=1&per_page=5&sort[deadline]=desc&sort[title]=asc"
        "&filter[tags][in][]=Summer+festival&filter[status][eq]=open"
    )
    assert resp.sort == {"deadline": "desc"} and resp.total == 1
    task = resp.items[0]
    assert task.tags == ["a", "b"] and task.created_at == "2026-01-01T00:00:00Z"
    assert task.references[0].may_open is True
    # the caller's options are not modified
    assert opts.sort["deadline"] is SortDirection.DESC


@pytest.mark.parametrize("sort", [[], {}, None])
def test_task_list_paged_sort_may_be_empty_array_or_object(h: Harness, sort: object) -> None:
    h.respond(json_body={"items": [], "page": 1, "per_page": 50, "total": 0, "sort": sort})
    assert h.call(lambda c: c.tasks.list_paged()).sort == {}
    assert h.query() == ""


def test_tasks_list_deprecated_endpoint_unchanged(h: Harness) -> None:
    h.respond(json_body=[TASK])
    assert h.call(lambda c: c.tasks.list())[0].tags == ["a", "b"]
    assert h.path() == "/task-management/tasks"


def test_user_list_paged(h: Harness) -> None:
    h.respond(
        json_body={
            "items": [{"uuid": "u", "id": 1, "email": "a@b"}],
            "page": 1,
            "per_page": 2,
            "sort_by": "lastname",
            "order": "desc",
            "total": 1,
        }
    )
    opts = UserListOptions(
        page=1, per_page=2, sort_by=UserSortBy.LASTNAME, order=UserSortOrder.DESC
    ).where(like("lastname", "Mill er"), in_("email", "a@b", "c@d"))
    resp = h.call(lambda c: c.users.list_paged(opts))
    assert h.path() == "/user-list"
    assert h.query() == (
        "page=1&per_page=2&sort_by=lastname&order=desc"
        "&filter[lastname][like][]=Mill+er&filter[email][in][]=a%40b&filter[email][in][]=c%40d"
    )
    assert resp.items[0].email == "a@b" and resp.total == 1


def test_user_sort_by_firstname() -> None:
    assert UserListOptions(sort_by=UserSortBy.FIRSTNAME).encode() == "sort_by=firstname"


def test_files_list_paged_strips_sort(h: Harness) -> None:
    h.respond(
        json_body={
            "items": [
                {"uuid": "f", "name": "a.txt", "type": "text/plain", "size": 3, "data_uri": "/d"}
            ],
            "page": 2,
            "per_page": 2,
            "total": 5,
            "sort": [],
        }
    )
    opts = ListOptions(page=2, per_page=2).sort_by("name").where(like("name", "a"))
    resp = h.call(lambda c: c.files.list_paged(opts))
    assert h.path() == "/files"
    assert h.query() == "page=2&per_page=2&filter[name][like][]=a"
    assert opts.sort  # caller's options untouched
    assert (resp.page, resp.total, resp.items[0].name) == (2, 5, "a.txt")


def test_files_list_paged_without_options(h: Harness) -> None:
    h.respond(json_body={"items": [], "page": 1, "per_page": 50, "total": 0})
    h.call(lambda c: c.files.list_paged())
    assert h.query() == ""


def test_persons_filters_and_quick_search(h: Harness) -> None:
    h.respond(json_body={"items": [], "page": 1, "per_page": 50, "total": 0})
    h.respond(json_body={"count": 0})
    opts = PersonListOptions(per_page=5).where(eq("email", "a@b")).where(like("name", "x"))
    opts.quick_search = "Ann Lee"
    h.call(lambda c: c.persons.list(opts))
    assert h.query() == (
        "per_page=5&filter[email][eq]=a%40b&filter[name][like][]=x&quick_search=Ann+Lee"
    )
    h.call(lambda c: c.persons.count(PersonListOptions(quick_search="zz")))
    assert (h.path(), h.query()) == ("/persons/count", "quick_search=zz")


def test_page_options_encoding() -> None:
    assert PageOptions().encode() == ""
    assert PageOptions(page=0, per_page=0).encode() == ""
    assert PageOptions(per_page=3).encode() == "per_page=3"


def _rental(**kw: object) -> CreateRentalCase:
    return CreateRentalCase(
        title="Laptop",
        renter=RentalCaseRenter(RenterType.PLAIN, "Ann"),
        issue_date="2099-01-01",
        due_date="2099-01-05",
        responsible_user_uuid="u",
        **kw,  # type: ignore[arg-type]
    )


def test_rental_create_with_result(h: Harness) -> None:
    h.respond(
        201,
        json_body={"skipped_object_uuids": ["o-2"]},
        headers={"Location-UUID": "r-1", "Location": "/x/ignored"},
    )
    res = h.call(lambda c: c.rentals.create_with_result(_rental()))
    assert (h.requests[0].method, h.path()) == ("POST", "/rental-management/rental-case")
    assert res.uuid == "r-1" and res.skipped_object_uuids == ["o-2"]


@pytest.mark.parametrize(
    "content", [b"", b"  ", b"not json", b"[1]", b"{}", b'{"skipped_object_uuids": null}']
)
def test_rental_create_with_result_never_has_none_skipped(h: Harness, content: bytes) -> None:
    h.respond(201, content=content, headers={"Location": "/customer-api/v1/rental/r-9"})
    res = h.call(lambda c: c.rentals.create_with_result(_rental()))
    assert res.uuid == "r-9" and res.skipped_object_uuids == []


def test_rental_create_returns_uuid_and_prefers_location_uuid(h: Harness) -> None:
    h.respond(201, json_body={"skipped_object_uuids": ["o"]}, headers={"Location-UUID": "r-1"})
    assert h.call(lambda c: c.rentals.create(_rental())) == "r-1"


def test_rental_create_with_result_requires_renter(h: Harness) -> None:
    rental = CreateRentalCase(
        title="x", renter=None, issue_date="a", due_date="b", responsible_user_uuid="u"
    )
    with pytest.raises(RentalCaseRenterRequiredError):
        h.call(lambda c: c.rentals.create_with_result(rental))
    assert h.requests == []


def test_rental_tags_and_notify_body(h: Harness) -> None:
    assert "tags" not in _rental().to_dict() and "notify" not in _rental().to_dict()
    assert "tags" not in _rental(tags=[]).to_dict()
    body = _rental(tags=["x"], notify=False).to_dict()
    assert body["tags"] == ["x"] and body["notify"] is False


def test_rental_update_tags_bodies(h: Harness) -> None:
    def upd(**kw: object) -> UpdateRentalCase:
        return UpdateRentalCase(
            title="L",
            renter=RentalCaseRenter(RenterType.PLAIN, "Ann"),
            issue_date="a",
            due_date="b",
            responsible_user_uuid="u",
            **kw,  # type: ignore[arg-type]
        )

    assert "tags" not in upd().to_dict() and "notify" not in upd().to_dict()
    assert upd(tags=[]).to_dict()["tags"] == []
    body = upd(tags=["x"], notify=True).to_dict()
    assert body["tags"] == ["x"] and body["notify"] is True
    h.call(lambda c: c.rentals.update("r", upd()))
    assert "tags" not in h.body()


def test_task_tags_bodies() -> None:
    assert "tags" not in CreateTask(title="t").to_dict()
    assert "tags" not in CreateTask(title="t", tags=[]).to_dict()
    assert CreateTask(title="t", tags=["a"]).to_dict()["tags"] == ["a"]
    # Deviation from Go: UpdateTask omits None tags (Go sends null); [] still clears.
    assert "tags" not in UpdateTask(title="t").to_dict()
    assert UpdateTask(title="t", tags=[]).to_dict()["tags"] == []
    assert UpdateTask(title="t", tags=["a"]).to_dict()["tags"] == ["a"]


def test_task_update_omits_unset_tags(h: Harness) -> None:
    h.call(lambda c: c.tasks.update("t", UpdateTask(title="x")))
    assert "tags" not in h.body()


def test_decode_new_read_fields() -> None:
    assert Task.from_dict({"uuid": "t"}).tags == []
    assert Task.from_dict({"tags": None}).tags == []
    assert TaskReference.from_dict({}).may_open is False
    assert RentalCaseReference.from_dict({"may_open": True}).may_open is True
    rc = RentalCase.from_dict({"uuid": "r", "tags": ["a"], "notify": True})
    assert rc.tags == ["a"] and rc.notify is True
    rc = RentalCase.from_dict({"uuid": "r"})
    assert rc.tags == [] and rc.notify is False


def test_field_definition_new_fields() -> None:
    fd = FieldDefinition.from_dict(
        {
            "uuid": "f",
            "field_type": {"name": "MULTI_SELECT"},
            "is_meta_field": True,
            "default_value": ["a", "b"],
        }
    )
    assert fd.is_meta_field is True
    assert fd.field_type.name is FieldTypeName.MULTI_SELECT
    assert fd.default_value_strings() == ["a", "b"]
    cat = FieldDefinition.from_dict({"field_type": {"name": "CATEGORY"}, "default_value": "x"})
    assert cat.field_type.name is FieldTypeName.CATEGORY
    assert cat.is_meta_field is False and cat.default_value_strings() is None
    assert FieldDefinition.from_dict({"default_value": [1]}).default_value_strings() is None


def test_rental_update_status_and_task_reference_status() -> None:
    from dataclasses import replace

    from seventhings.models import (
        PersonListOptions,
        RentalCaseRenter,
        RentalCaseStatus,
        RenterType,
        TaskReferenceInput,
        TaskReferenceStatus,
        TaskReferenceType,
        UserSortOrder,
    )
    from seventhings.models.persons import PersonListResponse

    rental = UpdateRentalCase(
        title="x",
        renter=RentalCaseRenter(RenterType.PLAIN, "Bob"),
        issue_date="2026-01-01",
        due_date="2026-01-02",
        responsible_user_uuid="u",
    )
    assert "status" not in rental.to_dict()
    rental = replace(rental, status=RentalCaseStatus.BORROWED)
    assert rental.to_dict()["status"] == "borrowed"

    ref = TaskReferenceInput("o", TaskReferenceType.ASSET)
    task = UpdateTask(title="T", references=[ref])
    body = task.to_dict()
    assert "attachments" not in body and "status" not in body["references"][0]
    task = replace(task, references=[replace(ref, status=TaskReferenceStatus.DONE)], attachments=[])
    body = task.to_dict()
    assert body["attachments"] == [] and body["references"][0]["status"] == "done"

    assert PersonListOptions(order=UserSortOrder.DESC).encode() == "sort[id]=DESC"
    assert PersonListResponse.from_dict({"items": [], "sort": {"id": "DESC"}}).sort == {
        "id": "DESC"
    }
