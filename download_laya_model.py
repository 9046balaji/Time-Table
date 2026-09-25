import os
import sys
import time
from huggingface_hub import snapshot_download

model_repo = "convaiinnovations/laya-typed-decisions"
target_dir = os.path.abspath(r"models/laya-typed-decisions")

print("=" * 60)
print(f"LAYA MODEL DOWNLOAD MANAGER")
print(f"Repository: {model_repo}")
print(f"Target Directory: {target_dir}")
print("=" * 60)

os.makedirs(target_dir, exist_ok=True)

start_time = time.time()
try:
    print(f"Starting snapshot download from Hugging Face...")
    downloaded_path = snapshot_download(
        repo_id=model_repo,
        local_dir=target_dir,
        local_dir_use_symlinks=False,
        resume_download=True
    )
    elapsed = round(time.time() - start_time, 2)
    print("\n" + "=" * 60)
    print(f"SUCCESS: Model downloaded in {elapsed} seconds!")
    print(f"Local Directory: {downloaded_path}")
    print("Files in model folder:")
    for root, dirs, files in os.walk(target_dir):
        for f in files:
            full_path = os.path.join(root, f)
            rel_path = os.path.relpath(full_path, target_dir)
            sz_mb = os.path.getsize(full_path) / (1024 * 1024)
            print(f"  - {rel_path} ({sz_mb:.2f} MB)")
    print("=" * 60)
except Exception as e:
    print(f"\nERROR downloading model: {e}")
    sys.exit(1)
