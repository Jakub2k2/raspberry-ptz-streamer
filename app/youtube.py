from __future__ import annotations

"""YouTube archive lifecycle.

Deletion is deliberately disabled until OAuth credentials are configured and an
end-to-end private-stream test records the exact video IDs created by this appliance.
The production rule will delete ONLY IDs recorded by this application and only
when completed_at is older than 24 hours.
"""

from typing import Any
from . import state

RETENTION_HOURS = 24


def retention_status() -> dict[str, Any]:
    st = state.load()
    broadcasts = st.get("broadcasts") or []
    return {
        "retention_hours": RETENTION_HOURS,
        "deletion_enabled": False,
        "tracked_broadcasts": len(broadcasts),
        "reason": "Fail-closed: OAuth YouTube i śledzenie ID transmisji nie są jeszcze aktywne",
    }
