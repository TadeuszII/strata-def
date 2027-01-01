import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Double, MetaData, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase

## Name patterns of all constraints and indexes, so a migration can refer to each one by name.
NAMING_CONVENTION = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}

## Column type for JSON data; None is stored as SQL NULL, not as the JSON value null.
JSON_TYPE = JSONB(none_as_null=True)


##### Common base of all tables: one metadata object with the naming rules and the mapping from
##### Python types to PostgreSQL types.
class Base(DeclarativeBase):
    ## Registry of all tables, with the naming rules for their constraints.
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    ## PostgreSQL type used for each Python type in a Mapped annotation.
    type_annotation_map = {  # noqa: RUF012
        str: Text(),
        float: Double(),
        datetime: DateTime(timezone=True),
        uuid.UUID: Uuid(),
        dict[str, Any]: JSON_TYPE,
        list[Any]: JSON_TYPE,
    }


#### Builds a CHECK that limits a text column to a fixed set of values.
#### Needs column: name of the column; values: allowed texts, also members of a StrEnum, without
#### quote characters.
#### Writes the condition "column IN (...)"; an empty column (NULL) passes it.
#### Returns the CheckConstraint named "<column>_allowed".
def allowed_values(column: str, values: Iterable[str]) -> CheckConstraint:
    ## Allowed values as a comma-separated list of SQL literals.
    literals = ", ".join(f"'{value}'" for value in values)
    return CheckConstraint(f"{column} IN ({literals})", name=f"{column}_allowed")
