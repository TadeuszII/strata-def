import os

from sqlalchemy import URL

## Environment variable with the host name or address of the database server.
DB_HOST_ENV = "DB_HOST"

## Environment variable with the TCP port of the database server.
DB_PORT_ENV = "DB_PORT"

## Environment variable with the name of the database.
DB_NAME_ENV = "DB_NAME"

## Environment variable with the name of the database user.
DB_USER_ENV = "DB_USER"

## Environment variable with the password of the database user.
DB_PASSWORD_ENV = "DB_PASSWORD"

## Port used when DB_PORT is missing or empty.
DEFAULT_DB_PORT = 5432

## SQLAlchemy driver name: PostgreSQL through psycopg 3.
DB_DRIVER = "postgresql+psycopg"


#### Builds the database address from the environment.
#### Needs the environment variables DB_HOST, DB_NAME, DB_USER and DB_PASSWORD; DB_PORT is
#### optional and defaults to 5432.
#### Reads every variable and passes the parts to SQLAlchemy separately, so special characters
#### in the password need no escaping. Raises ValueError naming the variable when a required one
#### is missing or empty, or when the port is wrong; the password is never part of a message.
#### Returns the sqlalchemy.URL, whose text form shows the password as "***".
def load_database_url() -> URL:
    return URL.create(
        DB_DRIVER,
        username=_read_required(DB_USER_ENV),
        password=_read_required(DB_PASSWORD_ENV),
        host=_read_required(DB_HOST_ENV),
        port=_read_port(),
        database=_read_required(DB_NAME_ENV),
    )


#### Reads a required variable from the environment.
#### Needs name: the environment variable.
#### Treats a value made only of spaces as empty; raises ValueError with the name when there is
#### no value.
#### Returns the value unchanged, because spaces may belong to a password.
def _read_required(name: str) -> str:
    ## Text of the variable, "" when it is not set.
    value = os.environ.get(name, "")
    ### The variable is missing or empty: report its name.
    if not value.strip():
        raise ValueError(f"{name} must be set")
    return value


#### Reads the port of the database server from the environment.
#### Needs the environment variable DB_PORT; a missing or empty one takes the default.
#### Parses the text as a whole number and checks the TCP range 1-65535; raises ValueError
#### naming the variable when it is not a valid port.
#### Returns the port number.
def _read_port() -> int:
    ## Text of the variable with surrounding spaces removed, "" when it is not set.
    text = os.environ.get(DB_PORT_ENV, "").strip()
    ### The variable is missing or empty: use the default.
    if not text:
        return DEFAULT_DB_PORT
    ### The text is not a whole number between 1 and 65535: report the variable and its value.
    if not (text.isascii() and text.isdigit() and 1 <= int(text) <= 65535):
        raise ValueError(f"{DB_PORT_ENV} must be a port number 1-65535, got {text!r}")
    return int(text)
