from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from app.core import deps
from app.core.config import ALLOWED_EXTENSIONS, BASE_DIR
from app.models import User

router = APIRouter(prefix="/api/samples", tags=["meta"])
SAMPLES_DIR = BASE_DIR / "samples" / "generated"

def _safe_sample_path(name: str) -> Path:
    """Resolve name inside SAMPLES_DIR; 404 on any escape or missing file."""
    base = SAMPLES_DIR.resolve()
    path = (base / name).resolve()
    if not path.is_relative_to(base) or not path.is_file():
        raise HTTPException(404, "Unknown sample file.")
    return path

@router.get("")
def list_samples(_: User = Depends(deps.get_current_user)) -> list[dict]:
    if not SAMPLES_DIR.is_dir():
        return []
    return [{"name": p.name, "size_kb": p.stat().st_size // 1024}
            for p in sorted(SAMPLES_DIR.iterdir())
            if p.suffix.lower() in ALLOWED_EXTENSIONS]

@router.get("/{name}")
def get_sample(name: str, _: User = Depends(deps.get_current_user)) -> FileResponse:
    return FileResponse(_safe_sample_path(name))
