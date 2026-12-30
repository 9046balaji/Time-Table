"""Runtime compensating security mitigations shared across ALL entrypoints (NEW-79).

Applied idempotently by FastAPI (``backend/main.py``), Celery
(``backend/tasks/celery_app.py``), export services, and CLI scripts.
Note: compensating runtime controls do NOT replace upgrading vulnerable
dependencies once upstream releases a patched version.
"""

from __future__ import annotations

import logging

logger = logging.getLogger("app.security_mitigations")

_PILLOW_IMAGEMATH_MITIGATION_APPLIED = False


def apply_pillow_imagemath_mitigation() -> bool:
    """Disable ``PIL.ImageMath`` evaluation entrypoints (CVE-2026-137940).

    Pillow 13.0.0 (transitive via ``reportlab>=4.0.0``) has a known DoS
    vulnerability in ``ImageMath`` ``DIV_I``/``MOD_I`` (``INT32_MIN / -1`` SIGFPE).
    This application does not accept untrusted TIFF images or call ``PIL.ImageMath``.
    Returns ``True`` if ``PIL.ImageMath`` is present and patched/verified disabled.
    """
    global _PILLOW_IMAGEMATH_MITIGATION_APPLIED
    if _PILLOW_IMAGEMATH_MITIGATION_APPLIED:
        return True
    try:
        import PIL.ImageMath as pil_imagemath  # type: ignore[import-not-found]
    except Exception:
        return False

    def _blocked_imagemath(*_args, **_kwargs):
        raise RuntimeError(
            "PIL.ImageMath is disabled as a compensating control for CVE-2026-137940."
        )

    _blocked_imagemath.__name__ = "_blocked_pillow_imagemath"
    for fn_name in ("eval", "unsafe_eval", "lambda_eval"):
        if hasattr(pil_imagemath, fn_name):
            setattr(pil_imagemath, fn_name, _blocked_imagemath)
    _PILLOW_IMAGEMATH_MITIGATION_APPLIED = True
    logger.info("Applied compensating control disabling PIL.ImageMath (CVE-2026-137940).")
    return True


def is_pillow_imagemath_disabled() -> bool:
    """Verify at runtime whether ``PIL.ImageMath.{eval,unsafe_eval,lambda_eval}`` are disabled."""
    try:
        import PIL.ImageMath as pil_imagemath  # type: ignore[import-not-found]
    except Exception:
        return True
    for fn_name in ("eval", "unsafe_eval", "lambda_eval"):
        fn = getattr(pil_imagemath, fn_name, None)
        if fn is not None and getattr(fn, "__name__", "") != "_blocked_pillow_imagemath":
            return False
    return True
