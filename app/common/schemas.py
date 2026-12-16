"""Reusable Pydantic building blocks."""

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, Field, PlainSerializer, StringConstraints


def _reject_control_characters(value: str) -> str:
    # Postgres text cannot store NUL, and the others never appear in real input.
    if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        raise ValueError("Must not contain control characters")
    return value


# For free text that reaches the database: Annotated[str, StringConstraints(...), NoControlChars].
# Keep it last. Placed before StringConstraints, it makes Pydantic check the length
# before stripping whitespace, so "   " would pass min_length=1.
NoControlChars = AfterValidator(_reject_control_characters)

SearchText = Annotated[str, StringConstraints(max_length=120), NoControlChars]

# Money in requests: more than 2 decimals is an error, never silently rounded.
MoneyIn = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2)]
# Money in responses: always a string with 2 decimals, because a JSON number would
# become a float in the clients.
MoneyOut = Annotated[Decimal, PlainSerializer(lambda value: f"{value:.2f}", return_type=str)]
