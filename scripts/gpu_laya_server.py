import os
import time
from typing import Dict, Any, Optional
import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import uvicorn

from contextlib import asynccontextmanager

# Must set USE_TF=0 before importing laya
os.environ.setdefault("USE_TF", "0")
import warnings
warnings.filterwarnings("ignore", category=RuntimeWarning, module="laya")

@asynccontextmanager
async def lifespan(app: FastAPI):
    engine.load_model()
    yield

app = FastAPI(
    title="VFSTR Laya GPU Inference Microservice",
    description="High-throughput GPU inference server for ModernBERT-large 421M Laya System 1 Model",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class PredictRequest(BaseModel):
    text: str
    questions: Dict[str, Any]

class LayaEngine:
    def __init__(self):
        self.router = None
        self.device = "cpu"
        self.gpu_name = "None"
        self.load_time_s = 0.0

    def load_model(self):
        import laya
        
        target_device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = target_device
        if target_device == "cuda":
            self.gpu_name = torch.cuda.get_device_name(0)
        
        # Locate local weights
        candidates = [
            "models/laya-typed-decisions",
            "../models/laya-typed-decisions",
            "/app/models/laya-typed-decisions",
            os.path.abspath(os.path.join(os.path.dirname(__file__), "../models/laya-typed-decisions")),
        ]
        local_weights = next((c for c in candidates if os.path.exists(os.path.join(c, "model.safetensors"))), None)
        model_source = local_weights if local_weights else "convaiinnovations/laya-typed-decisions"
        
        print(f"[Laya GPU Server] Loading model from '{model_source}' onto [{target_device}: {self.gpu_name}]...")
        t0 = time.perf_counter()
        self.router = laya.load(model_source, device=target_device)
        self.load_time_s = time.perf_counter() - t0
        print(f"[Laya GPU Server] Loaded successfully in {self.load_time_s:.2f}s!")
        
        # Warmup if CUDA
        if target_device == "cuda":
            warmup_q = {
                "action": {
                    "type": "choice",
                    "instructions": "Warmup",
                    "criteria": {"PING": "Ping test"}
                }
            }
            self.router.predict("Warmup prompt", warmup_q)
            torch.cuda.synchronize()
            print("[Laya GPU Server] CUDA warm-up complete.")

engine = LayaEngine()

@app.get("/health")
def health_check():
    vram_alloc = 0.0
    vram_res = 0.0
    if torch.cuda.is_available():
        vram_alloc = round(torch.cuda.memory_allocated(0) / (1024 * 1024), 1)
        vram_res = round(torch.cuda.memory_reserved(0) / (1024 * 1024), 1)
        
    return {
        "status": "healthy",
        "ready": engine.router is not None,
        "device": engine.device,
        "gpu_name": engine.gpu_name,
        "vram_allocated_mb": vram_alloc,
        "vram_reserved_mb": vram_res,
        "load_time_s": round(engine.load_time_s, 2)
    }

@app.post("/predict")
def predict(req: PredictRequest):
    if not engine.router:
        raise HTTPException(status_code=503, detail="Laya model not loaded")
    
    t0 = time.perf_counter()
    if engine.device == "cuda":
        torch.cuda.synchronize()
        
    result = engine.router.predict(req.text, req.questions)
    
    if engine.device == "cuda":
        torch.cuda.synchronize()
        
    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    
    return {
        "answers": result.get("answers", {}),
        "latency_ms": latency_ms,
        "device": engine.device,
        "gpu_name": engine.gpu_name
    }

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8001"))
    host = os.getenv("HOST", "0.0.0.0")
    print(f"[Laya GPU Server] Starting FastAPI server on http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="info")
