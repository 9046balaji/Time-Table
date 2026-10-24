#!/usr/bin/env python3
"""
Von 1.3 Model Download & Verification Helper.

Downloads or verifies the wfzyx/von model weights
from HuggingFace Hub into models/von/.

Model details:
  - Repository: wfzyx/von
  - Architecture: ModernBERT-large (395M) + Option-Marker scoring head
  - Context length: 8,192 tokens
  - License: Apache-2.0
  - Files:
      * model.safetensors      (~1.5 GB — ModernBERT-large backbone)
      * option_marker.pt       (Option-Marker scoring head)
      * marker_calibration.json (Calibration map and order-invariance settings)
      * config.json, tokenizer* (Standard HF config & tokenizer)

Usage:
    python download_von_model.py            # Download if not present
    python download_von_model.py --verify   # Verify existing weights only
    python download_von_model.py --force    # Force re-download
"""

import argparse
import os
import sys
import time
from pathlib import Path


HF_REPO_ID = "wfzyx/von"
LOCAL_DIR = Path(__file__).parent / "models" / "von"
REQUIRED_FILES = [
    "model.safetensors",
    "option_marker.pt",
    "marker_calibration.json",
    "config.json",
    "tokenizer.json",
]
MIN_SAFETENSORS_SIZE_MB = 1000  # Expected ~1.5 GB


def verify_local_weights(local_dir: Path) -> bool:
    """Verifies local Von model weights are complete."""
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
            if size_mb < MIN_SAFETENSORS_SIZE_MB:
                print(f"  FAIL model.safetensors too small: {size_mb:.1f} MB (expected >= {MIN_SAFETENSORS_SIZE_MB} MB)")
                all_ok = False
            else:
                print(f"  OK model.safetensors: {size_mb:.1f} MB")
        else:
            print(f"  OK {fname}")

    return all_ok


def download_model(local_dir: Path, force: bool = False) -> bool:
    """Downloads the Von model from HuggingFace Hub."""
    if not force and verify_local_weights(local_dir):
        print("\nLocal weights are complete. No download needed.")
        print("   Run with --force to re-download.")
        return True

    print(f"\nDownloading {HF_REPO_ID} to {local_dir}")
    print("   This will download ~1.5 GB. Please wait...\n")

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
            ignore_patterns=["assets/*", "*.log"],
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


def main():
    parser = argparse.ArgumentParser(
        description="Download and verify the Von 1.3 System 1 Decision Model."
    )
    parser.add_argument("--verify", action="store_true", help="Only verify, do not download.")
    parser.add_argument("--force", action="store_true", help="Force re-download even if weights exist.")
    args = parser.parse_args()

    print("=" * 60)
    print("  VFSTR ACSE Timetable Scheduler")
    print("  Von 1.3 System 1 Decision Model Setup Helper")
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

    print(f"\nReady! The Von engine can load from:\n   {LOCAL_DIR}")


if __name__ == "__main__":
    main()
