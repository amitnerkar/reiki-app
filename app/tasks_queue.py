from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta
from typing import Any, Dict

from google.cloud import tasks_v2
from google.protobuf import timestamp_pb2


def enqueue_http_task(
    *,
    project_id: str,
    location: str,
    queue: str,
    url: str,
    payload: Dict[str, Any],
    shared_secret: str,
    delay_seconds: int = 0,
) -> str:
    """
    Enqueue an HTTP task to call our Cloud Run endpoint.
    Uses a shared secret header for lightweight auth.
    """
    client = tasks_v2.CloudTasksClient()
    parent = client.queue_path(project_id, location, queue)

    body = json.dumps(payload).encode("utf-8")
    task = {
        "http_request": {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": url,
            "headers": {
                "Content-Type": "application/json",
                "X-Tasks-Secret": shared_secret,
            },
            "body": base64.b64encode(body),
        }
    }

    if delay_seconds > 0:
        ts = timestamp_pb2.Timestamp()
        ts.FromDatetime(datetime.utcnow() + timedelta(seconds=delay_seconds))
        task["schedule_time"] = ts

    resp = client.create_task(request={"parent": parent, "task": task})
    return resp.name