from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest
from pydantic import ValidationError

try:
    from scripts import gpu_laya_server
except ImportError:
    gpu_laya_server = None

pytestmark = pytest.mark.skipif(gpu_laya_server is None, reason="gpu_laya_server not importable")


def test_predict_request_rejects_questions_without_instructions():
    assert gpu_laya_server is not None
    with pytest.raises(ValidationError, match="requires non-empty instructions"):
        gpu_laya_server.PredictRequest(
            text="audit the timetable",
            questions={"q": {"type": "choice", "criteria": {"AUDIT": "Audit"}}},
        )


def test_predict_serializes_access_to_shared_laya_tokenizer(monkeypatch):
    assert gpu_laya_server is not None
    class ConcurrentRouter:
        def __init__(self):
            self.active_calls = 0
            self.max_active_calls = 0
            self.counter_lock = threading.Lock()

        def predict(self, text, questions):
            with self.counter_lock:
                self.active_calls += 1
                self.max_active_calls = max(self.max_active_calls, self.active_calls)
            time.sleep(0.03)
            with self.counter_lock:
                self.active_calls -= 1
            return {"answers": {"action": {"choice": "AUDIT"}}}

    router = ConcurrentRouter()
    monkeypatch.setattr(gpu_laya_server.engine, "router", router)
    monkeypatch.setattr(gpu_laya_server.engine, "device", "cpu")
    request = gpu_laya_server.PredictRequest(
        text="audit the timetable",
        questions={"action": {"type": "choice", "instructions": "Choose an action", "criteria": {"AUDIT": "Audit"}}},
    )

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(gpu_laya_server.predict, [request] * 4))

    assert all(result["answers"]["action"]["choice"] == "AUDIT" for result in results)
    assert router.max_active_calls == 1
