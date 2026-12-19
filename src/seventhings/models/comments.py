from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import _decode as d


@dataclass(frozen=True, slots=True)
class CommentUser:
    """Author or resolver of an object comment. ``name`` is None when the user no longer exists."""

    uuid: str
    name: str | None

    @classmethod
    def from_dict(cls, data: Any) -> CommentUser:
        m = d.obj(data if data is not None else {}, "comment user")
        return cls(uuid=d.string(m.get("uuid")), name=d.opt_string(m.get("name")))


@dataclass(frozen=True, slots=True)
class CommentResolution:
    """Who resolved a comment and when (``at`` is RFC 3339, UTC)."""

    at: str
    by: CommentUser

    @classmethod
    def from_dict(cls, data: Any) -> CommentResolution:
        m = d.obj(data, "comment resolution")
        return cls(at=d.string(m.get("at")), by=CommentUser.from_dict(m.get("by")))


@dataclass(frozen=True, slots=True)
class ObjectComment:
    """A comment on an object. ``resolution`` is None while the comment is open."""

    uuid: str
    text: str
    written_at: str
    author: CommentUser
    resolution: CommentResolution | None

    @classmethod
    def from_dict(cls, data: Any) -> ObjectComment:
        m = d.obj(data, "object comment")
        resolution = m.get("resolution")
        return cls(
            uuid=d.string(m.get("uuid")),
            text=d.string(m.get("text")),
            written_at=d.string(m.get("written_at")),
            author=CommentUser.from_dict(m.get("author")),
            resolution=None if resolution is None else CommentResolution.from_dict(resolution),
        )


@dataclass(frozen=True, slots=True)
class ObjectCommentInput:
    """Request body for writing a comment (``text`` must not be empty)."""

    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text}


@dataclass(frozen=True, slots=True)
class ObjectCommentListResponse:
    items: list[ObjectComment]
    page: int
    per_page: int
    total: int

    @classmethod
    def from_dict(cls, data: Any) -> ObjectCommentListResponse:
        m = d.obj(data, "comment list")
        return cls(
            items=[ObjectComment.from_dict(i) for i in d.arr(m.get("items"), "comment items")],
            page=d.integer(m.get("page")),
            per_page=d.integer(m.get("per_page")),
            total=d.integer(m.get("total")),
        )
