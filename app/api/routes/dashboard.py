from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core import deps
from app.models import User
from app.schemas.dashboard import DashboardOut
from app.services.analytics import dashboard_data

router = APIRouter(prefix="/api/dashboard", tags=["analytics"])

@router.get("", response_model=DashboardOut)
def dashboard(_: User = Depends(deps.get_current_user),
              db: Session = Depends(deps.get_db)):
    return dashboard_data(db)
