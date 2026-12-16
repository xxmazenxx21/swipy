import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    StringConstraints,
    model_validator,
)

from app.common.schemas import NoControlChars

CategoryName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), NoControlChars
]
Position = Annotated[int, Field(ge=0, le=1_000_000)]


class CategoryCreate(BaseModel):
    name: CategoryName
    image_url: HttpUrl
    position: Position | None = None  # default: after the last category


class CategoryUpdate(BaseModel):
    """Only the fields that are sent change. None of them can be cleared."""

    name: CategoryName | None = None
    image_url: HttpUrl | None = None
    position: Position | None = None

    @model_validator(mode="after")
    def check_sent_fields(self) -> Self:
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class CategoryOrder(BaseModel):
    """All of the brand's category ids, in the new order."""

    category_ids: list[uuid.UUID]


class CategoryPublic(BaseModel):
    """What anyone can see."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    image_url: str
    position: int


class CategoryResponse(CategoryPublic):
    """What the brand's owner sees."""

    products_count: int
    created_at: datetime
    updated_at: datetime
