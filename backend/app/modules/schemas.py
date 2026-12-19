"""Shared Pydantic helpers."""
import uuid
from datetime import datetime
from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict

T = TypeVar("T")


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class Msg(BaseModel):
    message: str


def paginate(page: int, page_size: int, max_size: int = 500) -> tuple[int, int]:
    page = max(1, page)
    page_size = max(1, min(page_size, max_size))
    return (page - 1) * page_size, page_size
