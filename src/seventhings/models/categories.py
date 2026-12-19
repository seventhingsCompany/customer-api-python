from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import _decode as d


@dataclass(frozen=True, slots=True)
class Category:
    """An object category (see ``client.categories.list``)."""

    uuid: str
    id: int
    name: str
    position: int

    @classmethod
    def from_dict(cls, data: Any) -> Category:
        m = d.obj(data, "category")
        return cls(
            uuid=d.string(m.get("uuid")),
            id=d.integer(m.get("id")),
            name=d.string(m.get("name")),
            position=d.integer(m.get("position")),
        )


@dataclass(frozen=True, slots=True)
class CategoryListResponse:
    """A page of categories. ``total`` counts all categories, not only this page."""

    items: list[Category]
    page: int
    per_page: int
    total: int

    @classmethod
    def from_dict(cls, data: Any) -> CategoryListResponse:
        m = d.obj(data, "category list")
        return cls(
            items=[Category.from_dict(i) for i in d.arr(m.get("items"), "category items")],
            page=d.integer(m.get("page")),
            per_page=d.integer(m.get("per_page")),
            total=d.integer(m.get("total")),
        )
