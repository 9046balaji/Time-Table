"""Explicit GPU-service smoke lane; ordinary unit tests remain offline."""
import math
import os
import urllib.error
import urllib.request
import json

import pytest

pytestmark = [pytest.mark.no_db, pytest.mark.integration,
              pytest.mark.skipif(os.getenv("RUN_LAYA_SERVICE_TESTS") != "1",
                                 reason="Set RUN_LAYA_SERVICE_TESTS=1 for actual Laya service inference")]


def test_real_laya_service_decision():
    from app.services.laya_service import RemoteLayaRouter
    url = os.environ["LAYA_SERVICE_URL"].rstrip("/")
    with urllib.request.urlopen(url + "/health", timeout=5) as response:
        health = json.load(response)
    assert health["ready"] is True
    assert health["device"] in {"cuda", "cpu"}
    criteria = {"REPAIR_ROOM_FAILURE": "Repair unavailable room", "DISPATCH_SUBSTITUTE": "Replace absent faculty"}
    result = RemoteLayaRouter(url).predict("The classroom projector is broken and the room is unavailable.", {
        "action": {"type": "choice", "instructions": "Choose the required timetable action", "criteria": criteria},
    })
    assert result["device"] == health["device"]
    assert result["latency_ms"] > 0
    answer = result["answers"]["action"]
    assert answer["choice"] in criteria
    probability = answer.get("probability", answer.get("confidence"))
    assert isinstance(probability, (float, int)) and math.isfinite(probability)
    assert 0 <= probability <= 1


def test_real_laya_service_rejects_invalid_payload():
    url = os.environ["LAYA_SERVICE_URL"].rstrip("/")
    request = urllib.request.Request(url + "/predict", data=b'{"text":"invalid","questions":{}}',
                                     headers={"Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request, timeout=5)
    assert error.value.code == 422
