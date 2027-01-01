import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from strata_def_core.db.base import JSON_TYPE, Base, allowed_values
from strata_def_core.ids import new_uuid7


##### Calibration of the raw scores of one layer version; at most one is active at a time.
class CalibrationMap(Base):
    ## Table name.
    __tablename__ = "calibration_maps"
    ## Allowed values and the index that keeps one active map per layer version.
    __table_args__ = (
        allowed_values("method", ("platt", "isotonic")),
        Index(
            "uq_calibration_maps_active_layer",
            "layer_id",
            "layer_version",
            unique=True,
            postgresql_where=text("active"),
        ),
    )

    ## Id of the map, UUID version 7.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid7)
    ## Id of the calibrated layer.
    layer_id: Mapped[str]
    ## Version of the calibrated layer in SemVer form.
    layer_version: Mapped[str]
    ## Versions of the artifacts the layer used, by artifact name.
    artifact_versions: Mapped[dict[str, Any]]
    ## Calibration method: "platt" or "isotonic".
    method: Mapped[str]
    ## Fitted parameters of the method.
    params: Mapped[dict[str, Any]]
    ## Data set the map was fitted on; None when not recorded.
    fitted_on_dataset_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("datasets.id"))
    ## Whether the map is in use.
    active: Mapped[bool]
    ## Moment the map was created.
    created_at: Mapped[datetime]


##### Settings of one layer: whether it runs and its own configuration.
class LayerSetting(Base):
    ## Table name.
    __tablename__ = "layer_settings"

    ## Id of the layer.
    layer_id: Mapped[str] = mapped_column(primary_key=True)
    ## Whether the layer runs.
    enabled: Mapped[bool]
    ## Configuration of the layer.
    config: Mapped[dict[str, Any]]
    ## Moment of the last change.
    updated_at: Mapped[datetime]
    ## Admin who made the last change; None when no admin did.
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"))


##### One setting of the whole system, stored under its key.
class SystemSetting(Base):
    ## Table name.
    __tablename__ = "system_settings"

    ## Name of the setting.
    key: Mapped[str] = mapped_column(primary_key=True)
    ## Value of the setting as JSON.
    value: Mapped[Any] = mapped_column(JSON_TYPE, nullable=False)
    ## Moment of the last change.
    updated_at: Mapped[datetime]
    ## Admin who made the last change; None when no admin did.
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("admins.id"))
