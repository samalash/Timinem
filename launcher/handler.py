"""AWS Lambda handler for Timinem Launcher (HTTP Interactions, Watchdog, Custom Resource)."""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import boto3

try:
    from launcher.discord_ed25519 import verify_ed25519
except ModuleNotFoundError:  # pragma: no cover - Lambda zip root layout
    from discord_ed25519 import verify_ed25519

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

MAX_TIMESTAMP_SKEW_SECONDS = 120
DISCORD_API_BASE = "https://discord.com/api/v10"

COMMANDS_PAYLOAD: list[dict[str, Any]] = [
    {
        "name": "startup",
        "description": "Starts the Timinem music server on demand (~45-60s boot time).",
        "type": 1,
    },
    {
        "name": "status",
        "description": "Checks whether the Timinem music server is sleeping, starting, or running.",
        "type": 1,
    },
    {
        "name": "shutdown",
        "description": "Stops the running Timinem music server immediately.",
        "type": 1,
    },
]

_SSM_CACHE: dict[str, str] = {}


def _get_ssm_param(name: str, *, ssm_client: Any = None) -> str:
    """Fetch and cache an encrypted SSM parameter across warm Lambda invocations."""
    if name in _SSM_CACHE:
        return _SSM_CACHE[name]
    client = ssm_client or boto3.client("ssm")
    resp = client.get_parameter(Name=name, WithDecryption=True)
    value = str(resp["Parameter"]["Value"]).strip()
    _SSM_CACHE[name] = value
    return value


def _json_response(status_code: int, body: dict[str, Any] | str) -> dict[str, Any]:
    payload = body if isinstance(body, str) else json.dumps(body)
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": payload,
    }


def _default_http_request(
    url: str,
    *,
    method: str,
    data: bytes,
    headers: dict[str, str],
) -> tuple[int, str]:
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def _send_cfn_response(
    event: dict[str, Any],
    context: Any,
    status: str,
    *,
    reason: str = "",
    physical_id: str | None = None,
    http_request: Callable[..., tuple[int, str]] = _default_http_request,
) -> None:
    response_url = event["ResponseURL"]
    default_reason = f"See CloudWatch Log Stream: {getattr(context, 'log_stream_name', '')}"
    body = json.dumps(
        {
            "Status": status,
            "Reason": reason or default_reason,
            "PhysicalResourceId": physical_id
            or event.get("PhysicalResourceId")
            or f"discord-commands-{os.environ.get('LAUNCHER_APP_ID', 'app')}",
            "StackId": event["StackId"],
            "RequestId": event["RequestId"],
            "LogicalResourceId": event["LogicalResourceId"],
            "Data": {},
        }
    ).encode("utf-8")
    # S3 pre-signed ResponseURL rejects requests with an unexpected Content-Type header.
    http_request(response_url, method="PUT", data=body, headers={"Content-Type": ""})


def _register_slash_commands(
    app_id: str,
    bot_token: str,
    *,
    http_request: Callable[..., tuple[int, str]] = _default_http_request,
) -> None:
    url = f"{DISCORD_API_BASE}/applications/{app_id}/commands"
    body = json.dumps(COMMANDS_PAYLOAD).encode("utf-8")
    headers = {
        "Authorization": f"Bot {bot_token}",
        "Content-Type": "application/json",
        "User-Agent": "TiminemLauncher/1.0",
    }
    status, text = http_request(url, method="PUT", data=body, headers=headers)
    if status < 200 or status >= 300:
        raise RuntimeError(f"Discord command sync failed ({status}): {text}")


def _handle_cloudformation_event(
    event: dict[str, Any],
    context: Any,
    *,
    ssm_client: Any = None,
    http_request: Callable[..., tuple[int, str]] = _default_http_request,
) -> dict[str, Any]:
    request_type = event.get("RequestType")
    app_id = os.environ["LAUNCHER_APP_ID"].strip()
    physical_id = f"discord-commands-{app_id}"
    try:
        if request_type in {"Create", "Update"}:
            token_param = os.environ["LAUNCHER_TOKEN_PARAM"].strip()
            bot_token = _get_ssm_param(token_param, ssm_client=ssm_client)
            _register_slash_commands(app_id, bot_token, http_request=http_request)
        _send_cfn_response(
            event,
            context,
            "SUCCESS",
            physical_id=physical_id,
            http_request=http_request,
        )
    except Exception as exc:
        logger.exception("Custom resource failed")
        _send_cfn_response(
            event,
            context,
            "FAILED",
            reason=str(exc),
            physical_id=physical_id,
            http_request=http_request,
        )
    return {"status": "handled", "requestType": request_type}


def _list_active_tasks(ecs_client: Any, cluster: str, family: str) -> list[str]:
    task_arns: list[str] = []
    for desired_status in ("RUNNING", "PENDING"):
        resp = ecs_client.list_tasks(
            cluster=cluster,
            family=family,
            desiredStatus=desired_status,
        )
        task_arns.extend(resp.get("taskArns", []))
    return task_arns


def _describe_active_tasks(
    ecs_client: Any, cluster: str, family: str
) -> list[dict[str, Any]]:
    arns = _list_active_tasks(ecs_client, cluster, family)
    if not arns:
        return []
    resp = ecs_client.describe_tasks(cluster=cluster, tasks=arns)
    return list(resp.get("tasks", []))


def _format_uptime(task: dict[str, Any], now_dt: datetime) -> str:
    anchor = task.get("startedAt") or task.get("createdAt")
    if not isinstance(anchor, datetime):
        return "unknown"
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=UTC)
    elapsed_sec = max(0, int((now_dt - anchor).total_seconds()))
    hours, rem = divmod(elapsed_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    if hours > 0:
        return f"{hours}h {minutes}m"
    if minutes > 0:
        return f"{minutes}m {seconds}s"
    return f"{seconds}s"


def _handle_watchdog_event(
    *,
    ecs_client: Any,
    now_dt: datetime,
) -> dict[str, Any]:
    cluster = os.environ["ECS_CLUSTER_ARN"]
    family = os.environ["ECS_TASK_FAMILY"]
    max_hours = float(os.environ.get("MAX_RUNTIME_HOURS", "6"))
    max_seconds = max_hours * 3600

    tasks = _describe_active_tasks(ecs_client, cluster, family)
    stopped: list[str] = []
    for task in tasks:
        anchor = task.get("startedAt") or task.get("createdAt")
        if not isinstance(anchor, datetime):
            continue
        if anchor.tzinfo is None:
            anchor = anchor.replace(tzinfo=UTC)
        age_seconds = (now_dt - anchor).total_seconds()
        if age_seconds >= max_seconds:
            task_arn = str(task["taskArn"])
            ecs_client.stop_task(
                cluster=cluster,
                task=task_arn,
                reason=f"Exceeded max runtime ceiling of {max_hours:g}h",
            )
            stopped.append(task_arn)
            logger.info("Watchdog stopped overdue task %s (age %.0fs).", task_arn, age_seconds)

    return {"checked": len(tasks), "stopped": stopped}


def _handle_discord_command(
    command_name: str,
    *,
    ecs_client: Any,
    now_dt: datetime,
) -> str:
    cluster = os.environ["ECS_CLUSTER_ARN"]
    task_def = os.environ["ECS_TASK_DEFINITION"]
    family = os.environ["ECS_TASK_FAMILY"]
    subnets = [s.strip() for s in os.environ["ECS_SUBNET_IDS"].split(",") if s.strip()]
    security_group = os.environ["ECS_SECURITY_GROUP_ID"].strip()
    max_hours = os.environ.get("MAX_RUNTIME_HOURS", "6")

    tasks = _describe_active_tasks(ecs_client, cluster, family)

    if command_name == "startup":
        if tasks:
            status = str(tasks[0].get("lastStatus", "RUNNING"))
            uptime = _format_uptime(tasks[0], now_dt)
            return f"Timinem is already **{status.lower()}** (uptime: `{uptime}`)."

        ecs_client.run_task(
            cluster=cluster,
            taskDefinition=task_def,
            launchType="FARGATE",
            count=1,
            networkConfiguration={
                "awsvpcConfiguration": {
                    "subnets": subnets,
                    "securityGroups": [security_group],
                    "assignPublicIp": "ENABLED",
                }
            },
        )
        return (
            "Waking up **Timinem** on AWS Fargate... "
            "It should appear online in **~45-60 seconds**!"
        )

    if command_name == "status":
        if not tasks:
            return (
                "Timinem is currently **sleeping** (`$0` compute running). "
                "Use `/startup` to wake it."
            )
        task = tasks[0]
        status = str(task.get("lastStatus", "UNKNOWN"))
        uptime = _format_uptime(task, now_dt)
        return (
            f"Timinem is **{status.lower()}** "
            f"(uptime: `{uptime}`, auto-watchdog cap: `{max_hours}h`)."
        )

    if command_name == "shutdown":
        if not tasks:
            return "Timinem is already **sleeping**."
        for task in tasks:
            ecs_client.stop_task(
                cluster=cluster,
                task=str(task["taskArn"]),
                reason="Stopped via /shutdown command",
            )
        return f"Stopping **{len(tasks)}** running Timinem task(s)."

    return f"Unknown command `{command_name}`."


def _handle_http_event(
    event: dict[str, Any],
    *,
    ecs_client: Any,
    now_fn: Callable[[], float],
    now_dt: datetime,
) -> dict[str, Any]:
    http_meta = event.get("requestContext", {}).get("http", {})
    method = str(http_meta.get("method", event.get("httpMethod", ""))).upper()
    if method != "POST":
        return _json_response(405, {"error": "Method Not Allowed"})

    headers = {str(k).lower(): str(v) for k, v in (event.get("headers") or {}).items()}
    signature = headers.get("x-signature-ed25519", "")
    timestamp = headers.get("x-signature-timestamp", "")
    raw_body = str(event.get("body") or "")

    try:
        ts_int = int(timestamp)
    except ValueError:
        return _json_response(401, {"error": "Invalid signature timestamp"})

    if abs(now_fn() - ts_int) > MAX_TIMESTAMP_SKEW_SECONDS:
        return _json_response(401, {"error": "Stale signature timestamp"})

    public_key = os.environ["LAUNCHER_PUBLIC_KEY"].strip()
    signed_payload = timestamp.encode("utf-8") + raw_body.encode("utf-8")
    if not verify_ed25519(public_key, signature, signed_payload):
        return _json_response(401, {"error": "Invalid request signature"})

    payload = json.loads(raw_body)
    interaction_type = payload.get("type")
    if interaction_type == 1:
        return _json_response(200, {"type": 1})

    if interaction_type == 2:
        command_name = str(payload.get("data", {}).get("name", ""))
        message = _handle_discord_command(command_name, ecs_client=ecs_client, now_dt=now_dt)
        return _json_response(200, {"type": 4, "data": {"content": message}})

    return _json_response(400, {"error": "Unsupported interaction type"})


def lambda_handler(
    event: dict[str, Any],
    context: Any,
    *,
    ecs_client: Any = None,
    ssm_client: Any = None,
    http_request: Callable[..., tuple[int, str]] = _default_http_request,
    now_fn: Callable[[], float] = time.time,
) -> dict[str, Any]:
    """Unified Lambda entrypoint for Discord HTTP Interactions, EventBridge, and CloudFormation."""
    if "RequestType" in event and "ResponseURL" in event:
        return _handle_cloudformation_event(
            event, context, ssm_client=ssm_client, http_request=http_request
        )

    ecs = ecs_client or boto3.client("ecs")
    now_dt = datetime.fromtimestamp(now_fn(), tz=UTC)

    if event.get("source") == "aws.events":
        return _handle_watchdog_event(ecs_client=ecs, now_dt=now_dt)

    return _handle_http_event(event, ecs_client=ecs, now_fn=now_fn, now_dt=now_dt)
