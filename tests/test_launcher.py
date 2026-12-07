"""Synchronous unit tests for the Timinem Launcher AWS Lambda handler."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from launcher import handler

_FAKE_PUB_KEY = "00" * 32


class _FakeECS:
    def __init__(self, tasks: list[dict[str, Any]] | None = None) -> None:
        self.tasks = tasks or []
        self.run_calls: list[dict[str, Any]] = []
        self.stop_calls: list[dict[str, Any]] = []

    def list_tasks(self, *, cluster: str, family: str, desiredStatus: str) -> dict[str, Any]:
        matching = [
            t["taskArn"]
            for t in self.tasks
            if t.get("lastStatus") == desiredStatus
        ]
        return {"taskArns": matching}

    def describe_tasks(self, *, cluster: str, tasks: list[str]) -> dict[str, Any]:
        return {"tasks": [t for t in self.tasks if t["taskArn"] in tasks]}

    def run_task(self, **kwargs: Any) -> dict[str, Any]:
        self.run_calls.append(kwargs)
        return {"tasks": [{"taskArn": "arn:aws:ecs:us-east-2:111122223333:task/new"}]}

    def stop_task(self, **kwargs: Any) -> dict[str, Any]:
        self.stop_calls.append(kwargs)
        return {}


class _FakeSSM:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = values

    def get_parameter(self, *, Name: str, WithDecryption: bool) -> dict[str, Any]:
        return {"Parameter": {"Value": self._values[Name]}}


@pytest.fixture(autouse=True)
def _lambda_env(monkeypatch: pytest.MonkeyPatch) -> None:
    handler._SSM_CACHE.clear()
    monkeypatch.setenv("LAUNCHER_APP_ID", "111222333444555666")
    monkeypatch.setenv("LAUNCHER_PUBLIC_KEY", _FAKE_PUB_KEY)
    monkeypatch.setenv("LAUNCHER_TOKEN_PARAM", "/timinem/launcher-bot-token")
    monkeypatch.setenv("ECS_CLUSTER_ARN", "arn:aws:ecs:us-east-2:111122223333:cluster/timinem")
    monkeypatch.setenv(
        "ECS_TASK_DEFINITION", "arn:aws:ecs:us-east-2:111122223333:task-definition/timinem:1"
    )
    monkeypatch.setenv("ECS_TASK_FAMILY", "timinem")
    monkeypatch.setenv("ECS_SUBNET_IDS", "subnet-aaa,subnet-bbb")
    monkeypatch.setenv("ECS_SECURITY_GROUP_ID", "sg-12345")
    monkeypatch.setenv("MAX_RUNTIME_HOURS", "6")


def _http_event(
    *,
    method: str = "POST",
    timestamp: str = "1700000000",
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "requestContext": {"http": {"method": method}},
        "headers": {
            "x-signature-ed25519": "aa" * 64,
            "x-signature-timestamp": timestamp,
        },
        "body": json.dumps(body or {"type": 1}),
    }


def test_http_rejects_non_post_and_stale_or_bad_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ecs = _FakeECS()

    resp_get = handler.lambda_handler(
        _http_event(method="GET"), None, ecs_client=ecs, now_fn=lambda: 1700000000.0
    )
    assert resp_get["statusCode"] == 405

    resp_stale = handler.lambda_handler(
        _http_event(timestamp="1700000000"),
        None,
        ecs_client=ecs,
        now_fn=lambda: 1700000500.0,
    )
    assert resp_stale["statusCode"] == 401

    monkeypatch.setattr(handler, "verify_ed25519", lambda _k, _s, _m: False)
    resp_bad_sig = handler.lambda_handler(
        _http_event(), None, ecs_client=ecs, now_fn=lambda: 1700000000.0
    )
    assert resp_bad_sig["statusCode"] == 401


def test_http_ping_and_startup_status_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "verify_ed25519", lambda _k, _s, _m: True)
    now = 1700000000.0

    # PING
    ecs = _FakeECS()
    ping_resp = handler.lambda_handler(
        _http_event(body={"type": 1}), None, ecs_client=ecs, now_fn=lambda: now
    )
    assert ping_resp["statusCode"] == 200
    assert json.loads(ping_resp["body"]) == {"type": 1}

    # /status when sleeping
    status_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "status"}}),
        None,
        ecs_client=ecs,
        now_fn=lambda: now,
    )
    sleeping_content = json.loads(status_resp["body"])["data"]["content"]
    assert (
        sleeping_content
        == "Timinem is currently **sleeping**. Use `/timinem` or `/startup` to wake it."
    )

    # /startup when sleeping starts Fargate task
    start_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "startup"}}),
        None,
        ecs_client=ecs,
        now_fn=lambda: now,
    )
    assert len(ecs.run_calls) == 1
    assert ecs.run_calls[0]["launchType"] == "FARGATE"
    assert ecs.run_calls[0]["networkConfiguration"]["awsvpcConfiguration"]["subnets"] == [
        "subnet-aaa",
        "subnet-bbb",
    ]
    startup_content = json.loads(start_resp["body"])["data"]["content"]
    assert (
        startup_content
        == "Waking up **Timinem**... It should appear online in about 60 seconds."
    )

    # /timinem alias when sleeping also wakes Timinem
    ecs_alias = _FakeECS()
    alias_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "timinem"}}),
        None,
        ecs_client=ecs_alias,
        now_fn=lambda: now,
    )
    assert len(ecs_alias.run_calls) == 1
    assert json.loads(alias_resp["body"])["data"]["content"] == startup_content

    # /startup when already running does NOT spawn duplicate task
    now_dt = datetime.fromtimestamp(now, tz=UTC)
    ecs_running = _FakeECS(
        tasks=[
            {
                "taskArn": "arn:aws:ecs:us-east-2:111122223333:task/abc",
                "lastStatus": "RUNNING",
                "startedAt": now_dt - timedelta(minutes=12),
            }
        ]
    )
    dup_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "startup"}}),
        None,
        ecs_client=ecs_running,
        now_fn=lambda: now,
    )
    assert len(ecs_running.run_calls) == 0
    dup_content = json.loads(dup_resp["body"])["data"]["content"]
    assert dup_content == "Timinem is already **running** (uptime: `12m 0s`)."

    # /timinem alias when already running also does NOT spawn duplicate task
    dup_alias_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "timinem"}}),
        None,
        ecs_client=ecs_running,
        now_fn=lambda: now,
    )
    assert len(ecs_running.run_calls) == 0
    assert json.loads(dup_alias_resp["body"])["data"]["content"] == dup_content
    assert "timinem" in {cmd["name"] for cmd in handler.COMMANDS_PAYLOAD}

    # /status when running
    running_status_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "status"}}),
        None,
        ecs_client=ecs_running,
        now_fn=lambda: now,
    )
    running_status_content = json.loads(running_status_resp["body"])["data"]["content"]
    assert running_status_content == "Timinem is **running** (uptime: `12m 0s`)."

    # /shutdown stops active tasks
    stop_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "shutdown"}}),
        None,
        ecs_client=ecs_running,
        now_fn=lambda: now,
    )
    assert len(ecs_running.stop_calls) == 1
    stop_content = json.loads(stop_resp["body"])["data"]["content"]
    assert stop_content == "Putting **Timinem** to sleep."

    # /shutdown when already sleeping
    sleep_stop_resp = handler.lambda_handler(
        _http_event(body={"type": 2, "data": {"name": "shutdown"}}),
        None,
        ecs_client=ecs,
        now_fn=lambda: now,
    )
    sleep_stop_content = json.loads(sleep_stop_resp["body"])["data"]["content"]
    assert sleep_stop_content == "Timinem is already **sleeping**."

    # Public-facing messages and command descriptions omit infra/cost details
    forbidden = ("fargate", "$0", "watchdog", "task", "on demand", "boot time")
    all_copy = [
        sleeping_content,
        startup_content,
        dup_content,
        running_status_content,
        stop_content,
        sleep_stop_content,
        *(cmd["description"] for cmd in handler.COMMANDS_PAYLOAD),
    ]
    for text in all_copy:
        lowered = text.lower()
        assert all(term not in lowered for term in forbidden), f"Unexpected infra term in {text!r}"


def test_watchdog_stops_only_overdue_tasks() -> None:
    now = 1700000000.0
    now_dt = datetime.fromtimestamp(now, tz=UTC)
    ecs = _FakeECS(
        tasks=[
            {
                "taskArn": "arn:task/fresh",
                "lastStatus": "RUNNING",
                "startedAt": now_dt - timedelta(hours=1),
            },
            {
                "taskArn": "arn:task/overdue",
                "lastStatus": "RUNNING",
                "startedAt": now_dt - timedelta(hours=7),
            },
        ]
    )

    result = handler.lambda_handler(
        {"source": "aws.events"}, None, ecs_client=ecs, now_fn=lambda: now
    )
    assert result["checked"] == 2
    assert result["stopped"] == ["arn:task/overdue"]
    assert len(ecs.stop_calls) == 1
    assert ecs.stop_calls[0]["task"] == "arn:task/overdue"


def test_cloudformation_custom_resource_create_and_delete() -> None:
    http_calls: list[tuple[str, str, dict[str, str], bytes]] = []

    def fake_http(
        url: str, *, method: str, data: bytes, headers: dict[str, str]
    ) -> tuple[int, str]:
        http_calls.append((url, method, headers, data))
        return 200, "{}"

    ssm = _FakeSSM({"/timinem/launcher-bot-token": "launcher-secret-token"})

    create_event = {
        "RequestType": "Create",
        "ResponseURL": "https://s3.example.invalid/cfn-response",
        "StackId": "arn:stack",
        "RequestId": "req-1",
        "LogicalResourceId": "LauncherCommandsRegistration",
    }
    handler.lambda_handler(create_event, None, ssm_client=ssm, http_request=fake_http)

    assert len(http_calls) == 2
    assert http_calls[0][0].endswith("/applications/111222333444555666/commands")
    assert http_calls[0][1] == "PUT"
    assert http_calls[0][2]["Authorization"] == "Bot launcher-secret-token"
    assert http_calls[1][0] == "https://s3.example.invalid/cfn-response"
    assert http_calls[1][2] == {"Content-Type": ""}
    assert json.loads(http_calls[1][3])["Status"] == "SUCCESS"

    # Delete must skip Discord API call and still PUT SUCCESS to ResponseURL
    http_calls.clear()
    delete_event = {**create_event, "RequestType": "Delete", "RequestId": "req-2"}
    handler.lambda_handler(delete_event, None, ssm_client=ssm, http_request=fake_http)

    assert len(http_calls) == 1
    assert http_calls[0][0] == "https://s3.example.invalid/cfn-response"
    assert json.loads(http_calls[0][3])["Status"] == "SUCCESS"
