# ${message}

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}

${"##"} Id of this migration.
revision: str = ${repr(up_revision)}

${"##"} Id of the migration this one follows; None for the first one.
down_revision: str | Sequence[str] | None = ${repr(down_revision)}

${"##"} Names of the branch this migration starts; None when it starts none.
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}

${"##"} Ids of other migrations that must run first; None when there are none.
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


${"####"} Applies the schema change.
${"####"} Needs the connection opened by env.py.
${"####"} Returns nothing.
def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


${"####"} Undoes the schema change.
${"####"} Needs the connection opened by env.py.
${"####"} Returns nothing.
def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
