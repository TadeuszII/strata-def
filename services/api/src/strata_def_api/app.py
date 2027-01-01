from strata_def_aggregator.judges.weights import load_weights_judge
from strata_def_aggregator.orchestrator import LayerEntry
from strata_def_core.db import load_database_url
from strata_def_core.settings import load_scan_settings
from url_brand.layer import MANIFEST as URL_BRAND_MANIFEST
from url_brand.layer import run as run_url_brand
from url_lexical.layer import MANIFEST as URL_LEXICAL_MANIFEST
from url_lexical.layer import run as run_url_lexical

from strata_def_api.factory import create_app
from strata_def_api.settings import load_api_settings

# Composition root: the only place that chooses the layers of the running system. The layer
# template is an example only and is never wired in.

## Default application: the url_lexical and url_brand layers, the weights judge and settings
## with the database address from the environment.
app = create_app(
    layers=[
        LayerEntry(URL_LEXICAL_MANIFEST, run_url_lexical),
        LayerEntry(URL_BRAND_MANIFEST, run_url_brand),
    ],
    judge=load_weights_judge(),
    scan_settings=load_scan_settings(),
    api_settings=load_api_settings(),
    database_url=load_database_url(),
)
