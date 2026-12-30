"""Live checks for writing the status of rental cases and of a task's objects."""

from __future__ import annotations

import pytest

from seventhings import APIError, Client
from seventhings.models import (
    CreateRentalCase,
    CreateTask,
    PersonListOptions,
    RentalCaseReferenceInput,
    RentalCaseRenter,
    RentalCaseStatus,
    RenterType,
    TaskReferenceInput,
    TaskReferenceStatus,
    UpdateRentalCase,
    UpdateTask,
    UserListOptions,
    UserSortOrder,
    eq,
)

from .conftest import unique_suffix
from .test_live_v21728 import Cleanup, cleanup, first_user_uuid, temp_object

__all__ = ["cleanup"]

pytestmark = pytest.mark.integration


def test_rental_status(client: Client, cleanup: Cleanup) -> None:
    ref = temp_object(client, cleanup, "rcstatus")
    user = first_user_uuid(client)
    fields = {
        "title": f"sdk-rental-status-{unique_suffix()}",
        "renter": RentalCaseRenter(RenterType.PLAIN, "Integration Tester"),
        "references": [RentalCaseReferenceInput(ref)],
        "issue_date": "2099-01-01",
        "due_date": "2099-01-05",
        "responsible_user_uuid": user,
        "notify": False,
    }
    uuid = client.rentals.create(CreateRentalCase(**fields))  # type: ignore[arg-type]
    cleanup(lambda: client.rentals.delete(uuid))
    assert client.rentals.get(uuid).status == RentalCaseStatus.REQUESTED

    def update(status: RentalCaseStatus | None) -> None:
        client.rentals.update(uuid, UpdateRentalCase(**fields, status=status))  # type: ignore[arg-type]

    # Handing out needs a confirmed case.
    with pytest.raises(APIError) as err:
        update(RentalCaseStatus.BORROWED)
    assert err.value.status_code == 400

    for status in (
        RentalCaseStatus.CONFIRMED,
        None,  # keeps the stored status
        RentalCaseStatus.BORROWED,
        RentalCaseStatus.COMPLETED,
    ):
        before = client.rentals.get(uuid).status
        update(status)
        assert client.rentals.get(uuid).status == (status or before)


def test_task_reference_status_slug_and_attachments(client: Client, cleanup: Cleanup) -> None:
    refs = [temp_object(client, cleanup, f"tref{i}") for i in range(2)]
    user = first_user_uuid(client)
    title = f"sdk-task-status-{unique_suffix()}"
    file = client.files.upload("sdk-status.txt", b"status")

    def inputs(status: TaskReferenceStatus | None) -> list[TaskReferenceInput]:
        return [TaskReferenceInput(refs[0], status=status), TaskReferenceInput(refs[1])]

    uuid = client.tasks.create(
        CreateTask(title, "2099-01-01", [user], inputs(None), [], attachments=[file], notify=False)
    )
    cleanup(lambda: client.tasks.delete(uuid))
    task = client.tasks.get(uuid)
    assert task.slug.startswith("TASK-")
    assert [a.uuid for a in task.attachments] == [file]

    client.tasks.update(
        uuid,
        UpdateTask(
            title,
            "2099-01-01",
            [user],
            inputs(TaskReferenceStatus.DONE),
            [],
            attachments=[],
            notify=False,
        ),
    )
    task = client.tasks.get(uuid)
    assert task.attachments == []
    print(
        "reference status after sending done:",
        {r.uuid == refs[0]: r.status for r in task.references},
    )


def test_person_sort_and_user_filter(client: Client) -> None:
    def ids(order: UserSortOrder) -> list[int]:
        opts = PersonListOptions(per_page=100, sort_by="created_at", order=order)
        return [p.id for p in client.persons.list(opts).items]

    first, last = ids(UserSortOrder.ASC), ids(UserSortOrder.DESC)
    assert client.persons.list(PersonListOptions(sort_by="id")).sort == {"id": "ASC"}
    if len(first) > 1:
        assert first != last
    nobody = UserListOptions(filters=[eq("email", "nobody@example.invalid")])
    assert list(client.users.all(nobody)) == []
