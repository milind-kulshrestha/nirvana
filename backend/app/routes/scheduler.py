"""Scheduler introspection — surfaces all APScheduler jobs for the dashboard."""

import re

from fastapi import APIRouter, Depends

from app.models.user import User
from app.routes.auth import get_current_user

router = APIRouter()

_AGENTIC_JOB_IDS = {
    "daily_briefing",
    "daily_briefing_catchup",
    "earnings_summary",
    "event_views_evening",
    "event_views_morning",
}
_CRON_FIELD_RE = re.compile(r"(\w+)='([^']*)'")


def _classify(job_id: str) -> str:
    if job_id in _AGENTIC_JOB_IDS or job_id.startswith("view_workflow:"):
        return "agentic"
    return "non_agentic"


@router.get("/jobs")
def list_jobs(current_user: User = Depends(get_current_user)):
    from app.lib.scheduler import scheduler

    jobs = []
    for job in scheduler.get_jobs():
        trigger_str = str(job.trigger)
        jobs.append(
            {
                "id": job.id,
                "name": job.name,
                "type": _classify(job.id),
                "next_run_time": job.next_run_time.isoformat()
                if job.next_run_time
                else None,
                "trigger": trigger_str,
                "cron_fields": dict(_CRON_FIELD_RE.findall(trigger_str)),
            }
        )
    jobs.sort(key=lambda j: (j["type"] != "agentic", j["next_run_time"] or ""))
    return jobs


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, current_user: User = Depends(get_current_user)):
    from app.lib.scheduler import scheduler
    from fastapi import HTTPException

    if job_id.startswith("view_workflow:"):
        raise HTTPException(
            status_code=400,
            detail="Delete view workflows via DELETE /api/files/views/{slug}",
        )
    job = scheduler.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    scheduler.remove_job(job_id)
    return None
