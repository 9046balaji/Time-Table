import os
import time
import threading
from typing import Dict, Any, Optional
try:
    import torch
except ImportError:  # The API/test environment does not install model dependencies.
    torch = None  # type: ignore[assignment]
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator
import uvicorn

from contextlib import asynccontextmanager

# Must set USE_TF=0 before importing laya
os.environ.setdefault("USE_TF", "0")
import warnings

@asynccontextmanager
async def lifespan(app: FastAPI):
    engine.load_model()
    yield

app = FastAPI(
    title="Timetable Laya Inference Microservice",
    description="Inference server for ModernBERT-large 421M Laya System 1 Model (CPU default, CUDA optional)",
    version="1.0.0",
    lifespan=lifespan
)

_raw_allowed_origins = os.getenv("LAYA_ALLOWED_ORIGINS", "")
_allowed_origins = [origin.strip() for origin in _raw_allowed_origins.split(",") if origin.strip()]
if _allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    )

class PredictRequest(BaseModel):
    text: str
    questions: Dict[str, Dict[str, Any]]

    @field_validator("questions")
    @classmethod
    def validate_questions(cls, questions: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        if not questions:
            raise ValueError("At least one Laya question is required")
        for question_id, definition in questions.items():
            instructions = definition.get("instructions")
            if not isinstance(instructions, str) or not instructions.strip():
                raise ValueError(f"Question '{question_id}' requires non-empty instructions")
        return questions

class LayaEngine:
    def __init__(self):
        self.router = None
        self.inference_lock = threading.Lock()
        self.device = "cpu"
        self.gpu_name = "None"
        self.load_time_s = 0.0
        self.calibration_warnings: list[str] = []

    def load_model(self):
        import laya
        
        requested_device = os.getenv("LAYA_DEVICE", "auto").strip().lower()
        if requested_device == "cpu":
            target_device = "cpu"
        elif requested_device == "cuda":
            target_device = "cuda" if torch is not None and torch.cuda.is_available() else "cpu"
        else:
            target_device = "cuda" if torch is not None and torch.cuda.is_available() else "cpu"
        self.device = target_device
        if target_device == "cuda":
            assert torch is not None
            self.gpu_name = torch.cuda.get_device_name(0)
        else:
            self.gpu_name = "None"
        
        # Locate local weights
        candidates = [
            "models/laya-typed-decisions",
            "../models/laya-typed-decisions",
            "/app/models/laya-typed-decisions",
            os.path.abspath(os.path.join(os.path.dirname(__file__), "../models/laya-typed-decisions")),
        ]
        local_weights = next((c for c in candidates if os.path.exists(os.path.join(c, "model.safetensors"))), None)
        model_source = local_weights if local_weights else "convaiinnovations/laya-typed-decisions"
        
        print(f"[Laya Server] Loading model from '{model_source}' onto [{target_device}: {self.gpu_name}]...")
        t0 = time.perf_counter()
        self.calibration_warnings = []
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            self.router = laya.load(model_source, device=target_device)
            for item in caught:
                if issubclass(item.category, RuntimeWarning):
                    msg = str(item.message)
                    self.calibration_warnings.append(msg)
                    print(f"[Laya Server][CALIBRATION WARNING] {msg}")
        self.load_time_s = time.perf_counter() - t0
        print(f"[Laya Server] Loaded successfully in {self.load_time_s:.2f}s!")
        
        # Warm up once on active device so first live request avoids lazy initialization spikes.
        warmup_q = {
            "action": {
                "type": "choice",
                "instructions": "Warmup",
                "criteria": {"PING": "Ping test"}
            }
        }
        self.router.predict("Warmup prompt", warmup_q)
        if target_device == "cuda" and torch is not None:
            torch.cuda.synchronize()
        print(f"[Laya Server] Warm-up complete on {target_device}.")

engine = LayaEngine()

@app.get("/health")
def health_check():
    vram_alloc = 0.0
    vram_res = 0.0
    if engine.device == "cuda" and torch is not None and torch.cuda.is_available():
        vram_alloc = round(torch.cuda.memory_allocated(0) / (1024 * 1024), 1)
        vram_res = round(torch.cuda.memory_reserved(0) / (1024 * 1024), 1)

    gnn_importable = False
    try:
        from backend.solver.neural_warm_start import HeterogeneousGNNWarmStarter  # noqa: F401
        gnn_importable = True
    except ImportError:
        try:
            from solver.neural_warm_start import HeterogeneousGNNWarmStarter  # noqa: F401
            gnn_importable = True
        except ImportError:
            gnn_importable = False

    return {
        "status": "healthy",
        "ready": engine.router is not None,
        "gnn_importable": gnn_importable,
        "device": engine.device,
        "gpu_name": engine.gpu_name,
        "vram_allocated_mb": vram_alloc,
        "vram_reserved_mb": vram_res,
        "load_time_s": round(engine.load_time_s, 2),
        "confidence_calibrated": len(engine.calibration_warnings) == 0,
        "calibration_warnings": engine.calibration_warnings,
    }


@app.get("/ready")
def readiness_check():
    """Readiness probe: returns 503 until Laya model loading and warm-up complete."""
    if engine.router is None:
        raise HTTPException(status_code=503, detail="Laya model not loaded yet")
    return {
        "status": "ready",
        "device": engine.device,
        "gpu_name": engine.gpu_name,
        "load_time_s": round(engine.load_time_s, 2),
    }

@app.post("/predict")
def predict(req: PredictRequest):
    if not engine.router:
        raise HTTPException(status_code=503, detail="Laya model not loaded")
    
    t0 = time.perf_counter()
    # Laya's shared fast tokenizer mutates truncation settings per request and
    # is not safe to use concurrently from FastAPI's worker threads.
    with engine.inference_lock:
        if engine.device == "cuda" and torch is not None:
            torch.cuda.synchronize()

        result = engine.router.predict(req.text, req.questions)

        if engine.device == "cuda" and torch is not None:
            torch.cuda.synchronize()
        
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    
    return {
        "answers": result.get("answers", {}),
        "latency_ms": latency_ms,
        "device": engine.device,
        "gpu_name": engine.gpu_name
    }


class GNNWarmStartRequest(BaseModel):
    sections: list[Dict[str, Any]]
    section_subjects: list[Dict[str, Any]]
    rooms: list[Dict[str, Any]]
    time_slots: Optional[list[Dict[str, Any]]] = None
    checkpoint_path: Optional[str] = None
    confidence_threshold: float = 0.08


@app.post("/gnn/warm_start")
def gnn_warm_start(req: GNNWarmStartRequest):
    if torch is None:
        raise HTTPException(status_code=503, detail="PyTorch unavailable in Laya server")
    t0 = time.perf_counter()
    try:
        from backend.solver.neural_warm_start import HeterogeneousGNNWarmStarter
    except ImportError:
        try:
            from solver.neural_warm_start import HeterogeneousGNNWarmStarter
        except ImportError:
            return {
                "hints": [],
                "policy_status": {
                    "available": False,
                    "status": "unavailable_solver_module_not_mounted",
                },
                "inference_enabled": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                "device": engine.device,
            }

    gnn = HeterogeneousGNNWarmStarter()
    if req.checkpoint_path:
        models_root = os.path.realpath(os.getenv("LAYA_MODELS_DIR", "/app/models"))
        candidate_raw = str(req.checkpoint_path)
        if "\x00" in candidate_raw or not candidate_raw.endswith(".pt"):
            raise HTTPException(status_code=400, detail="Invalid checkpoint path.")
        candidate = os.path.realpath(
            candidate_raw if os.path.isabs(candidate_raw) else os.path.join(models_root, candidate_raw)
        )
        try:
            inside = os.path.commonpath([models_root, candidate]) == models_root
        except ValueError:
            inside = False
        if not inside:
            raise HTTPException(status_code=400, detail="Checkpoint path must reside within LAYA_MODELS_DIR.")
        gnn.load_checkpoint(candidate, allowed_base_dir=models_root)
    hints = gnn.generate_warm_start_hints(
        sections=req.sections,
        section_subjects=req.section_subjects,
        rooms=req.rooms,
        time_slots=req.time_slots,
        confidence_threshold=req.confidence_threshold,
    )
    raw_status = gnn.policy_status if isinstance(gnn.policy_status, dict) else {}
    safe_policy_status = {
        "available": bool(raw_status.get("available", False)),
        "status": str(raw_status.get("status", "unknown")).split(":", 1)[0],
        "fallback": str(raw_status.get("fallback", "deterministic_rule_based")),
    }
    return {
        "hints": hints,
        "policy_status": safe_policy_status,
        "inference_enabled": gnn._inference_enabled,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        "device": engine.device,
    }

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8001"))
    host = os.getenv("HOST", "0.0.0.0")
    print(f"[Laya Server] Starting FastAPI server on http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")
