import logging

from alembic import context
from sqlalchemy import NullPool, create_engine
from strata_def_core.db import Base, load_database_url


#### Runs the requested Alembic command against the database named by the DB_* variables.
#### Needs the environment variables read by load_database_url and the Alembic context prepared
#### by the command line or by alembic.command.
#### Opens one connection, compares it with the models for autogenerate, and runs the migrations
#### in a transaction, so a failed migration leaves the schema unchanged.
#### Returns nothing.
def run_migrations() -> None:
    ## Engine that opens a single connection and keeps no pool.
    engine = create_engine(load_database_url(), poolclass=NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata)
        with context.begin_transaction():
            context.run_migrations()


# basicConfig does nothing when the calling program has already set up logging.
logging.basicConfig(format="%(levelname)s [%(name)s] %(message)s")
logging.getLogger("alembic").setLevel(logging.INFO)

run_migrations()
