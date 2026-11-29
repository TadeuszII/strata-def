from typing import Literal, Self

from pydantic import UUID7, AwareDatetime, Field, model_validator

from strata_def_contracts.common import (
    CONTRACT_VERSION,
    ContractModel,
    ContractVersion,
    LayerId,
    Mode,
    Origin,
)
from strata_def_contracts.target import Target


##### One hop in the redirect chain followed while loading the page.
class NavigationStep(ContractModel):
    ## Address the browser was at before this hop.
    url: str
    ## How the hop happened: an HTTP redirect code, a meta refresh or JavaScript.
    type: Literal["http_301", "http_302", "http_303", "http_307", "http_308", "meta_refresh", "js"]


##### Data collected by the Scraper for layers that need a snapshot of the page.
##### File fields hold s3:// references to objects in MinIO, not the files themselves.
class Artifacts(ContractModel):
    ## Id of the stored page snapshot.
    snapshot_id: str
    ## Address where loading the page ended.
    final_url: str
    ## Final address decomposed by the same function as the scan target.
    final_target: Target
    ## HTTP status of the final response, or None when no response was received.
    http_status: int | None
    ## s3:// reference to the HTML as received, or None when not stored.
    raw_html: str | None
    ## s3:// reference to the DOM after scripts ran, or None when not stored.
    rendered_dom: str | None
    ## s3:// reference to the page screenshot, or None when not stored.
    screenshot: str | None
    ## s3:// reference to the page favicon, or None when not stored.
    favicon: str | None
    ## Redirect hops from the scanned address to the final one, in order.
    navigation_chain: list[NavigationStep]
    ## Whether loading stopped before the page finished (e.g. at the deadline).
    load_interrupted: bool
    ## Moment the page was fetched, with time zone.
    fetched_at: AwareDatetime
    ## Name and version of the fetcher that loaded the page.
    fetcher: str


##### Input given to every layer for one scan: identity of the scan, its time budget
##### and the target address; artifacts only for layers that declare needs: [snapshot].
class LayerInput(ContractModel):
    ## Contract version of the message, "major.minor".
    contract_version: ContractVersion = CONTRACT_VERSION
    ## Id of this scan, UUID version 7.
    scan_id: UUID7
    ## Id of the parent scan for a sub-scan of the final address; None for a top scan.
    parent_scan_id: UUID7 | None = None
    ## Nesting level: 0 for a top scan, 1 for a sub-scan of the final address.
    depth: int = Field(default=0, ge=0, le=1)
    ## Whether the scan runs live or replays stored artifacts.
    mode: Mode
    ## Where the scan request came from.
    origin: Origin
    ## Id of the scan being replayed; set only in replay mode.
    replay_of_scan_id: UUID7 | None = None
    ## Moment the scan was created, with time zone.
    created_at: AwareDatetime
    ## Moment by which every layer must finish, with time zone; later than created_at.
    deadline_at: AwareDatetime
    ## Layer ids disabled for this scan.
    disabled_layers: list[LayerId] = Field(default_factory=list)
    ## Scanned address decomposed by parse_url.
    target: Target
    ## Scraper data; None for layers without needs: [snapshot].
    artifacts: Artifacts | None = None

    #### Checks the cross-field rules of the scan input.
    #### Needs the validated fields of the model.
    #### Runs each rule check in turn; the first broken rule raises ValueError.
    #### Returns the model itself.
    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        self._check_depth_matches_parent()
        self._check_mode_matches_replay()
        self._check_deadline_after_creation()
        return self

    #### Checks that a sub-scan, and only a sub-scan, names its parent.
    #### Needs depth and parent_scan_id.
    #### Compares "depth is 1" with "parent_scan_id is set".
    #### Returns nothing.
    def _check_depth_matches_parent(self) -> None:
        ### Depth 1 without a parent, or depth 0 with a parent: reject.
        if (self.depth == 1) != (self.parent_scan_id is not None):
            raise ValueError("depth must be 1 exactly when parent_scan_id is set")

    #### Checks that a replay, and only a replay, names the replayed scan.
    #### Needs mode and replay_of_scan_id.
    #### Compares "mode is replay" with "replay_of_scan_id is set".
    #### Returns nothing.
    def _check_mode_matches_replay(self) -> None:
        ### Replay without the replayed scan id, or live with it: reject.
        if (self.mode == Mode.REPLAY) != (self.replay_of_scan_id is not None):
            raise ValueError("mode must be 'replay' exactly when replay_of_scan_id is set")

    #### Checks that the deadline comes after the creation time.
    #### Needs created_at and deadline_at.
    #### Compares the two moments.
    #### Returns nothing.
    def _check_deadline_after_creation(self) -> None:
        ### The deadline is not later than the creation time: reject.
        if self.deadline_at <= self.created_at:
            raise ValueError("deadline_at must be later than created_at")
