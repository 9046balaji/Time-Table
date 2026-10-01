import time
import torch
import laya

def main():
    print("=" * 60)
    print("VFSTR LAYA GPU PERFORMANCE BENCHMARK (heart environment)")
    print("=" * 60)
    
    device_count = torch.cuda.device_count()
    print(f"CUDA Available     : {torch.cuda.is_available()}")
    print(f"Detected GPU Count : {device_count}")
    for i in range(device_count):
        print(f"  GPU #{i}           : {torch.cuda.get_device_name(i)}")
    
    print("\nLoading models/laya-typed-decisions onto CUDA...")
    t0 = time.perf_counter()
    router = laya.load("models/laya-typed-decisions", device="cuda")
    load_time_s = time.perf_counter() - t0
    print(f"Loaded successfully to device [{router.device}] in {load_time_s:.2f}s")
    
    # Check VRAM usage
    allocated_mb = torch.cuda.memory_allocated(0) / (1024 * 1024)
    reserved_mb = torch.cuda.memory_reserved(0) / (1024 * 1024)
    print(f"VRAM Allocated     : {allocated_mb:.1f} MB")
    print(f"VRAM Reserved      : {reserved_mb:.1f} MB")
    
    questions = {
        "action": {
            "type": "choice",
            "instructions": "Identify the primary scheduling operation requested by the university administrator.",
            "criteria": {
                "REPAIR_ROOM_FAILURE": "Fix or relocate a room with broken equipment, projector failure, or power cut",
                "DISPATCH_SUBSTITUTE": "Find a substitute or replacement faculty for an absent or sick instructor",
                "AUDIT_SCHEDULE": "Audit timetable, detect room clashes, verify AICTE faculty workload caps",
                "GENERATE_EXAM": "Generate mid-term or semester-end examination schedule with room spacing",
                "RECLAIM_GHOST_ROOM": "Free up a booked classroom where edge sensors detect zero students",
                "SYNTHESIZE_MASTER": "Run full multi-agent collaborative synthesis for the master timetable"
            }
        },
        "urgency": {
            "type": "score",
            "instructions": "How urgent is this request?",
            "criteria": ["low_routine", "medium_next_day", "critical_immediate"]
        }
    }
    
    # Warmup
    print("\nWarming up CUDA kernels and cuDNN...")
    router.predict("Initial warm-up inference query", questions)
    torch.cuda.synchronize()
    
    queries = [
        "Audit the department timetable for room clashes",
        "Dr. Sharma is on sick leave, find an immediate substitute for Machine Learning in AFTF-12",
        "Classroom 607 projector broke down, relocate 2nd year AIML section to an empty room",
        "Sensors report only 2 students in New Block 401 for scheduled 3-hour lab session",
        "Run master constraint optimization to synthesize semester 1 timetable"
    ]
    
    print("\nRunning warm GPU inference benchmark (5 distinct operational commands):")
    print("-" * 60)
    durations = []
    for i, q in enumerate(queries, 1):
        torch.cuda.synchronize()
        t_start = time.perf_counter()
        res = router.predict(q, questions)
        torch.cuda.synchronize()
        elapsed_ms = (time.perf_counter() - t_start) * 1000
        durations.append(elapsed_ms)
        action = res["answers"]["action"]["choice"]
        confidence = res["answers"]["action"].get("answer_confidence") or res["answers"]["action"].get("confidence", 0.95)
        print(f"  [{i}] {elapsed_ms:6.2f} ms | Action: {action:<22} | Confidence: {confidence:.2f} | Command: {q[:45]}...")
    
    print("-" * 60)
    print(f"Average Warm GPU Latency : {sum(durations) / len(durations):.2f} ms")
    print(f"Fastest GPU Latency      : {min(durations):.2f} ms")
    print(f"P95 GPU Latency          : {sorted(durations)[-1]:.2f} ms")
    print("=" * 60)

if __name__ == "__main__":
    main()
