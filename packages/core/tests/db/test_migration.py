from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, inspect, text
from strata_def_core.db import Base

pytestmark = pytest.mark.db

## Names of all tables of the schema.
TABLES = {
    "scans",
    "layer_results",
    "verdicts",
    "snapshots",
    "feedback",
    "admins",
    "admin_audit_log",
    "ground_truth",
    "datasets",
    "dataset_items",
    "experiments",
    "calibration_maps",
    "layer_settings",
    "system_settings",
}

## Every index that is not made by a primary key or a UNIQUE constraint, with the end of its
## definition in PostgreSQL.
INDEXES = {
    "ix_scans_created_at": "ON public.scans USING btree (created_at)",
    "ix_scans_registrable_domain": "ON public.scans USING btree (registrable_domain)",
    "ix_layer_results_layer_id_status": "ON public.layer_results USING btree (layer_id, status)",
    "ix_verdicts_scan_id_is_decisive": "ON public.verdicts USING btree (scan_id, is_decisive)",
    "uq_verdicts_decisive_scan_id": ("ON public.verdicts USING btree (scan_id) WHERE is_decisive"),
    "ix_ground_truth_first_seen": "ON public.ground_truth USING btree (first_seen)",
    "uq_ground_truth_label_source_url": (
        "ON public.ground_truth USING btree (label_source, md5(url)) "
        "WHERE (granularity = 'url'::text)"
    ),
    "uq_ground_truth_label_source_domain": (
        "ON public.ground_truth USING btree (label_source, registrable_domain) "
        "WHERE (granularity = 'domain'::text)"
    ),
    "uq_calibration_maps_active_layer": (
        "ON public.calibration_maps USING btree (layer_id, layer_version) WHERE active"
    ),
}


#### Counts the rows of every table in a database.
#### Needs engine: engine connected to the database.
#### Returns the number of rows by table name, without the table of Alembic.
def _row_counts(engine: Engine) -> dict[str, int]:
    ## Names of the tables to count.
    names = set(inspect(engine).get_table_names()) - {"alembic_version"}
    with engine.connect() as connection:
        return {
            name: connection.execute(text(f"SELECT count(*) FROM {name}")).scalar_one()
            for name in names
        }


#### Checks the whole life of the schema: created, removed and created again.
#### Needs empty_database: a database without a schema.
#### Runs upgrade, downgrade and upgrade; checks after each step which tables exist, and that
#### the new tables have no rows.
#### Returns nothing.
def test_upgrade_downgrade_upgrade_s_db4(empty_database: Any):
    ## Engine connected to the database.
    engine = empty_database.engine

    empty_database.upgrade()
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}
    assert _row_counts(engine) == dict.fromkeys(TABLES, 0)

    empty_database.downgrade()
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    with engine.connect() as connection:
        assert connection.execute(text("SELECT * FROM alembic_version")).all() == []

    empty_database.upgrade()
    assert set(inspect(engine).get_table_names()) == TABLES | {"alembic_version"}


#### Checks that the models describe the schema made by the migration.
#### Needs engine: engine of the migrated database.
#### Compares tables, columns, types, keys and indexes with Alembic, which does not look at
#### CHECK constraints; their names are compared separately.
#### Returns nothing.
def test_models_match_migration(engine: Engine):
    with engine.connect() as connection:
        ## Differences found by Alembic, each described as an operation.
        differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
        ## Names of the CHECK constraints in the database.
        database_checks = set(
            connection.execute(
                text(
                    "SELECT conname FROM pg_constraint "
                    "WHERE contype = 'c' AND connamespace = 'public'::regnamespace"
                )
            ).scalars()
        )
    ## Names of the CHECK constraints in the models.
    model_checks = {
        str(constraint.name)
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }

    assert differences == []
    assert database_checks == model_checks


#### Checks that exactly the planned indexes exist, with their columns and conditions.
#### Needs engine: engine of the migrated database.
#### Reads the definitions from PostgreSQL and leaves out indexes that belong to a primary key
#### or a UNIQUE constraint.
#### Returns nothing.
def test_planned_indexes_exist_s_db12(engine: Engine):
    with engine.connect() as connection:
        ## Full definition of each separate index by its name.
        definitions = dict(
            connection.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' "
                    "AND indexname NOT IN (SELECT conname FROM pg_constraint) "
                    "AND tablename <> 'alembic_version'"
                )
            ).all()
        )

    assert definitions.keys() == INDEXES.keys()
    ### Compare each definition with the planned one.
    for name, planned in INDEXES.items():
        ## Kind of the index at the start of its definition.
        kind = "CREATE UNIQUE INDEX" if name.startswith("uq_") else "CREATE INDEX"
        assert definitions[name] == f"{kind} {name} {planned}"


#### Checks that no column can hold an IP address or an identifier of the client.
#### Needs engine: engine of the migrated database.
#### Splits every column name into words and looks for words of that meaning; also looks for the
#### network address types of PostgreSQL.
#### Returns nothing.
def test_no_column_identifies_the_client_s_db10(engine: Engine):
    ## Words that would mean data about the client.
    forbidden_words = {"ip", "client", "user", "session", "device", "agent", "fingerprint"}
    ## Inspector of the database.
    inspector = inspect(engine)
    ### Go through all tables.
    for table in TABLES:
        ### Go through all columns of the table.
        for column in inspector.get_columns(table):
            assert not forbidden_words & set(column["name"].split("_")), (table, column["name"])
            assert str(column["type"]) not in {"INET", "CIDR", "MACADDR", "MACADDR8"}
