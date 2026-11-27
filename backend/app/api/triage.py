from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.device import Device
from ..services.ops201_triage import (
    get_live_lan_health,
    get_triage_status,
    list_triage_reports,
    run_device_triage,
    run_live_triage,
    run_simulated_triage,
)


router = APIRouter(
    prefix="/triage",
    tags=["OPS-201 Autonomous Triage"],
)


class TriageRunRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(
        default="On-demand autonomous incident triage triggered from NETOPS.",
        min_length=1,
        max_length=1000,
    )
    target_ip: str | None = Field(default=None)
    severity: str = Field(default="HIGH")
    device_id: int | None = Field(default=None)


class TriageSimulateRequest(BaseModel):
    scenario: str = Field(..., min_length=1)
    target_ip: str = Field(default="192.168.8.50")


@router.get("/status")
def triage_status():
    return get_triage_status()


@router.get("/lan-health")
def triage_lan_health(db: Session = Depends(get_db)):
    return get_live_lan_health(db)


@router.get("/reports")
def triage_reports(
    limit: int = Query(default=25, ge=1, le=100),
    db: Session = Depends(get_db),
):
    return {"reports": list_triage_reports(db, limit=limit)}


@router.post("/run")
def triage_run(payload: TriageRunRequest, db: Session = Depends(get_db)):
    try:
        return run_live_triage(
            db,
            title=payload.title,
            description=payload.description,
            target_ip=payload.target_ip,
            severity=payload.severity,
            device_id=payload.device_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OPS-201 triage failed: {exc}") from exc


@router.post("/device/{device_id}")
def triage_device(device_id: int, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="Device not found")
    try:
        return run_device_triage(db, device)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OPS-201 device triage failed: {exc}") from exc


@router.post("/simulate")
def triage_simulate(payload: TriageSimulateRequest, db: Session = Depends(get_db)):
    try:
        return run_simulated_triage(
            db,
            scenario=payload.scenario,
            target_ip=payload.target_ip,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"OPS-201 simulation failed: {exc}") from exc
