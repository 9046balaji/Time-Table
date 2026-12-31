#!/usr/bin/env python3
"""
Laya Model Download & Verification Helper.

Downloads or verifies the convaiinnovations/laya-typed-decisions model weights
from HuggingFace Hub into models/laya-typed-decisions/.

Usage:
    python scripts/download_laya_model.py            # Download if not present
    python scripts/download_laya_model.py --verify   # Verify existing weights only
    python scripts/download_laya_model.py --force    # Force re-download

Expected output directory: models/laya-typed-decisions/
Expected files:
  - model.safetensors       (~842 MB — ModernBERT-large, 421M params)
  - encoder/                (tokenizer encoder files)
  - tokenizer/              (tokenizer JSON files)
  - rl_agent_config.json    (laya primitives config: head_max_len: 256, max_len: 1024)
  - README.md               (model card)

Hardware Requirements:
  - VRAM: ~1.2 GB GPU (NVIDIA RTX 3060 or better recommended)
  - RAM:  ~4 GB system RAM during load
  - Disk: ~950 MB for weights + tokenizer
"""

import argparse
import os
import sys
import time
from pathlib import Path


HF_REPO_ID = "convaiinnovations/laya-typed-decisions"
LOCAL_DIR = Path(__file__).resolve().parent.parent / "models" / "laya-typed-decisions"
REQUIRED_FILES = ["model.safetensors", "rl_agent_config.json"]
MODEL_SAFETENSORS_MIN_SIZE_MB = 800  # ~842 MB expected


def verify_local_weights(local_dir: Path) -> bool:
    """Verifies local model weights are complete and not corrupted."""
    print(f"Verifying local weights at: {local_dir}")

    if not local_dir.exists():
        print("  FAIL Directory does not exist.")
        return False

    all_ok = True
    for fname in REQUIRED_FILES:
        fpath = local_dir / fname
        if not fpath.exists():
            print(f"  MISSING: {fname}")
            all_ok = False
        elif fname == "model.safetensors":
            size_mb = fpath.stat().st_size / (1024 * 1024)
            if size_mb < MODEL_SAFETENSORS_MIN_SIZE_MB:
                print(f"  FAIL model.safetensors too small: {size_mb:.1f} MB (expected >= {MODEL_SAFETENSORS_MIN_SIZE_MB} MB)")
                all_ok = False
            else:
                print(f"  OK model.safetensors: {size_mb:.1f} MB")
        else:
            print(f"  OK {fname}")

    for subdir in ["tokenizer", "encoder"]:
        sdpath = local_dir / subdir
        if sdpath.exists() and any(sdpath.iterdir()):
            print(f"  OK {subdir}/")
        else:
            print(f"  WARN {subdir}/ missing or empty")

    return all_ok


def download_model(local_dir: Path, force: bool = False) -> bool:
    """Downloads the Laya model from HuggingFace Hub."""
    if not force and verify_local_weights(local_dir):
        print("\nLocal weights are complete. No download needed.")
        print("   Run with --force to re-download.")
        return True

    print(f"\nDownloading {HF_REPO_ID} to {local_dir}")
    print("   This will download ~950 MB. Please wait...\n")

    local_dir.mkdir(parents=True, exist_ok=True)

    try:
        from huggingface_hub import snapshot_download  # type: ignore[import]
    except ImportError:
        print(
            "ERROR: huggingface_hub is not installed.\n"
            "   Install it: pip install huggingface_hub>=0.24.0"
        )
        return False

    start_t = time.time()
    try:
        snapshot_download(
            repo_id=HF_REPO_ID,
            local_dir=str(local_dir),
            local_dir_use_symlinks=False,
            ignore_patterns=["*.bin"],  # Prefer safetensors
        )
        elapsed = time.time() - start_t
        print(f"\nDownload complete in {elapsed:.1f}s.")
    except Exception as exc:
        print(f"\nERROR: Download failed: {exc}")
        print(
            "\nAlternative: Manually download from:\n"
            f"  https://huggingface.co/{HF_REPO_ID}\n"
            f"And place files in: {local_dir}"
        )
        return False

    return verify_local_weights(local_dir)


def test_load(local_dir: Path) -> bool:
    """Attempts to load the model and run a smoke-test inference."""
    print("\nRunning model load smoke test...")
    try:
        os.environ.setdefault("USE_TF", "0")
        import laya  # type: ignore[import]
        router = laya.load(str(local_dir))
        result = router.predict(
            "Room 604 projector is broken",
            {
                "action": {
                    "type": "choice",
                    "instructions": "What is the primary admin action?",
                    "criteria": {
                        "REPAIR_ROOM": "Fix the room or find alternative",
                        "CANCEL_CLASS": "Cancel the class for today",
                    },
                }
            },
        )
        chosen = result["answers"]["action"]["choice"]
        confidence = result["answers"]["action"].get("probability", 0.0)
        print(f"  PASS Smoke test: action={chosen} confidence={confidence:.2f}")
        return True
    except Exception as exc:
        print(f"  WARN Smoke test failed (model may still work): {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Download and verify the Laya System 1 Decision Model."
    )
    parser.add_argument("--verify", action="store_true", help="Only verify, do not download.")
    parser.add_argument("--force", action="store_true", help="Force re-download even if weights exist.")
    parser.add_argument("--test-load", action="store_true", help="After download, load model and run smoke test.")
    args = parser.parse_args()

    print("=" * 60)
    print("  VFSTR ACSE Timetable Scheduler")
    print("  Laya System 1 Decision Model Setup Helper")
    print("=" * 60)

    if args.verify:
        ok = verify_local_weights(LOCAL_DIR)
        if ok:
            print("\nAll required files present and valid.")
        else:
            print("\nVerification failed. Run without --verify to download.")
        sys.exit(0 if ok else 1)

    ok = download_model(LOCAL_DIR, force=args.force)
    if not ok:
        sys.exit(1)

    if args.test_load:
        test_load(LOCAL_DIR)

    print(f"\nReady! The Laya engine will load from:\n   {LOCAL_DIR}")
    print("   Start the backend: uvicorn app.main:app --reload")


if __name__ == "__main__":
    main()
