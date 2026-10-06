#!/usr/bin/env python3
"""
Clef-Flash (9B Quantized) Model Download & Connectivity Verification Helper.

Checks HuggingFace Hub remote metadata, tests network connectivity, and verifies
local weight availability for Cloudflare's Clef-Flash decision model family.

Usage:
    python download_clef_model.py --dry-run   # Test remote availability & metadata WITHOUT downloading
    python download_clef_model.py --verify   # Verify existing local model weights
    python download_clef_model.py            # Download weights (only when explicitly requested)

Expected repos supported:
  - bartowski/Cloudflare_clef-flash-GGUF (default Q4_K_M GGUF, ~5.4 GB)
  - Cloudflare/clef-flash (base model, ~18 GB)
"""

import argparse
import sys
import time
from pathlib import Path


from typing import Optional


DEFAULT_HF_REPO = "bartowski/Cloudflare_clef-flash-GGUF"
DEFAULT_GGUF_FILE = "Cloudflare_clef-flash-Q4_K_M.gguf"
BASE_HF_REPO = "Cloudflare/clef-flash"
LOCAL_DIR = Path(__file__).parent / "models" / "clef-flash"


def check_remote_availability(repo_id: str, filename: Optional[str] = None) -> bool:
    """
    Queries HuggingFace API to verify model repository & file accessibility
    WITHOUT downloading any model weight bytes.
    """
    print(f"\n[Dry Run] Testing remote connectivity to HuggingFace Hub...")
    print(f"  Repo: {repo_id}")
    if filename:
        print(f"  Target File: {filename}")

    try:
        from huggingface_hub import HfApi  # type: ignore[import]
        api = HfApi()

        start_t = time.time()
        info = api.model_info(repo_id=repo_id, files_metadata=True)
        elapsed = (time.time() - start_t) * 1000

        print(f"\n  SUCCESS Connected to HuggingFace Hub in {elapsed:.1f}ms")
        print(f"  Model ID: {info.id}")
        print(f"  Last Modified: {info.last_modified}")
        print(f"  SHA: {info.sha}")

        # Check file list
        files = [f.rfilename for f in info.siblings]
        print(f"  Remote file count: {len(files)}")

        if filename:
            matching_files = [f for f in info.siblings if f.rfilename == filename or f.rfilename.endswith(filename)]
            if matching_files:
                target = matching_files[0]
                size_mb = (target.size or 0) / (1024 * 1024)
                print(f"\n  OK Found target file: {target.rfilename}")
                print(f"  Size: {size_mb:.2f} MB (~{size_mb/1024:.2f} GB)")
                print("  Download verification test PASSED (No data downloaded).")
                return True
            else:
                print(f"\n  WARN Target file '{filename}' not found in repo.")
                print(f"  Available files (sample): {files[:5]}")
                return False

        return True

    except ImportError:
        print("\n  ERROR: huggingface_hub package is not installed.")
        print("  Install via: pip install huggingface_hub")
        return False
    except Exception as exc:
        print(f"\n  FAIL Connection/Metadata lookup failed: {exc}")
        return False


def verify_local_weights(local_dir: Path, filename: str) -> bool:
    """Verifies local model weights exist and are complete."""
    print(f"\nVerifying local weights at: {local_dir}")

    if not local_dir.exists():
        print("  INFO Local directory does not exist yet.")
        return False

    target_path = local_dir / filename
    if target_path.exists():
        size_mb = target_path.stat().st_size / (1024 * 1024)
        print(f"  OK Found local file: {filename} ({size_mb:.1f} MB)")
        return True

    print(f"  MISSING Local file: {filename}")
    return False


def download_model(repo_id: str, filename: str, local_dir: Path, force: bool = False) -> bool:
    """Downloads the model file from Hugging Face."""
    if not force and verify_local_weights(local_dir, filename):
        print("\nLocal weights exist. Download skipped.")
        return True

    print(f"\n[DOWNLOAD] Starting download from {repo_id} ({filename})...")
    local_dir.mkdir(parents=True, exist_ok=True)

    try:
        from huggingface_hub import hf_hub_download  # type: ignore[import]
        start_t = time.time()
        fpath = hf_hub_download(
            repo_id=repo_id,
            filename=filename,
            local_dir=str(local_dir),
        )
        elapsed = time.time() - start_t
        print(f"\nDownload complete in {elapsed:.1f}s -> {fpath}")
        return True
    except Exception as exc:
        print(f"\nERROR Download failed: {exc}")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Download and verify Clef-Flash (9B Quantized) Model Weights."
    )
    parser.add_argument("--dry-run", action="store_true", default=True, help="Test remote connectivity & metadata WITHOUT downloading.")
    parser.add_argument("--download", action="store_true", help="Execute actual model file download.")
    parser.add_argument("--verify", action="store_true", help="Verify local weights only.")
    parser.add_argument("--repo", type=str, default=DEFAULT_HF_REPO, help="HuggingFace repo ID.")
    parser.add_argument("--filename", type=str, default=DEFAULT_GGUF_FILE, help="Specific file to download/check.")

    args = parser.parse_args()

    print("=" * 65)
    print("  VFSTR ACSE Timetable Scheduler")
    print("  Clef-Flash (9B Quantized) Remote Connectivity & Setup Helper")
    print("=" * 65)

    if args.verify:
        ok = verify_local_weights(LOCAL_DIR, args.filename)
        sys.exit(0 if ok else 1)

    if args.download:
        ok = download_model(args.repo, args.filename, LOCAL_DIR)
        sys.exit(0 if ok else 1)

    # Default action: Dry Run (Test connectivity and metadata without downloading)
    ok = check_remote_availability(args.repo, args.filename)
    if ok:
        print("\nDry run completed successfully! HuggingFace endpoint is reachable and files are ready.")
        print("To execute an actual download, run: python download_clef_model.py --download")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
