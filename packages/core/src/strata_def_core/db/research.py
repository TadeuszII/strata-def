import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Index, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from strata_def_core.db.base import Base, allowed_values
from strata_def_core.ids import new_uuid7


##### Known label of an address or of a whole domain, taken from one source.
class GroundTruth(Base):
    ## Table name.
    __tablename__ = "ground_truth"
    ## Rules between columns, allowed values and indexes.
    __table_args__ = (
        CheckConstraint(
            "granularity <> 'url' OR (url IS NOT NULL AND url_redacted IS NOT NULL)",
            name="url_granularity_has_url",
        ),
        allowed_values("granularity", ("url", "domain")),
        allowed_values("label", ("phishing", "legit")),
        # A B-tree entry holds about 2700 bytes and an address may be longer, so the index keeps
        # the MD5 of the address.
        Index(
            "uq_ground_truth_label_source_url",
            "label_source",
            text("md5(url)"),
            unique=True,
            postgresql_where=text("granularity = 'url'"),
        ),
        Index(
            "uq_ground_truth_label_source_domain",
            "label_source",
            "registrable_domain",
            unique=True,
            postgresql_where=text("granularity = 'domain'"),
        ),
        Index(None, "first_seen"),
    )

    ## Id of the entry, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## What the label describes: one address ("url") or a whole domain ("domain").
    granularity: Mapped[str]
    ## Full labelled address; required with granularity "url".
    url: Mapped[str | None]
    ## Address without userinfo, query and fragment; required with granularity "url".
    url_redacted: Mapped[str | None]
    ## Registrable domain of the address, or the labelled domain itself.
    registrable_domain: Mapped[str]
    ## Label: "phishing" or "legit".
    label: Mapped[str]
    ## Name of the source of the label; an open list, because sources are added over time.
    label_source: Mapped[str]
    ## Id or address of the entry at its source; None when the source gives none.
    source_reference: Mapped[str | None]
    ## Moment the entry was first seen at its source.
    first_seen: Mapped[datetime]
    ## Moment the entry was last seen at its source.
    last_seen: Mapped[datetime]
    ## Moment the source removed the entry; None while it is listed.
    delisted_at: Mapped[datetime | None]
    ## Whether sources disagree about the label.
    conflict: Mapped[bool]
    ## Free notes; None when there are none.
    notes: Mapped[str | None]


##### One version of a data set used to train or evaluate the system.
class Dataset(Base):
    ## Table name.
    __tablename__ = "datasets"
    ## A name and a version identify the data set.
    __table_args__ = (UniqueConstraint("name", "version"),)

    ## Id of the data set, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Name of the data set.
    name: Mapped[str]
    ## Version of the data set.
    version: Mapped[str]
    ## Rules by which entries were divided into splits.
    split_rules: Mapped[dict[str, Any]]
    ## Hash of the content; None when not computed.
    content_hash: Mapped[str | None]
    ## Moment the content was frozen; None while it may change.
    frozen_at: Mapped[datetime | None]
    ## Description of the data set; None when not given.
    description: Mapped[str | None]


##### Membership of one labelled entry in one data set, with its split.
class DatasetItem(Base):
    ## Table name.
    __tablename__ = "dataset_items"
    ## Allowed values.
    __table_args__ = (allowed_values("split", ("train", "validation", "test")),)

    ## Data set the entry belongs to; first part of the primary key.
    dataset_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("datasets.id"), primary_key=True)
    ## Labelled entry; second part of the primary key.
    ground_truth_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ground_truth.id"), primary_key=True
    )
    ## Page snapshot used for the entry; None without one.
    snapshot_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("snapshots.id"))
    ## Split of the entry: "train", "validation" or "test".
    split: Mapped[str]


##### One run of an experiment, with what is needed to repeat it.
class Experiment(Base):
    ## Table name.
    __tablename__ = "experiments"

    ## Id of the experiment, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Name of the experiment.
    name: Mapped[str]
    ## Data set the experiment ran on; None without one.
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("datasets.id"))
    ## Settings of the experiment.
    config: Mapped[dict[str, Any]]
    ## Hash of the Git commit the code was at.
    git_commit: Mapped[str]
    ## Moment the experiment started.
    started_at: Mapped[datetime]
    ## Moment the experiment finished; None while it runs.
    finished_at: Mapped[datetime | None]
    ## Free notes; None when there are none.
    notes: Mapped[str | None]
