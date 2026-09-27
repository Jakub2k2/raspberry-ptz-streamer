"""YouTube archive lifecycle.

Deletion is deliberately disabled until OAuth credentials are configured and an
end-to-end private-stream test records the exact video IDs created by this appliance.
The production rule will delete ONLY IDs recorded by this application and only
when completed_at is older than 24 hours.
"""
RETENTION_HOURS = 24

def retention_status():
    return {"retention_hours": RETENTION_HOURS, "deletion_enabled": False, "reason": "OAuth and ownership-safe ID tracking not configured"}
