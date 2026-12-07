"""/api/v1 routes. Thin: all rules and permission checks live in the service."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from ..core.adapters import FixtureAdapter
from ..core.config import ROOT
from ..core.models import AuditEvent, Category, Draft, Email, FollowUp, Priority, SendRecord
from ..core.parsing import parse_mime
from ..core.security import Principal
from ..core.service import MailFlowService
from . import schemas as s
from .deps import get_principal, get_service

router = APIRouter(prefix="/api/v1")
Service = Depends(get_service)
User = Depends(get_principal)


@router.get("/me", tags=["auth"])
def me(who: Principal = User):
    return {"name": who.name, "role": who.role}


@router.post("/emails/ingest", tags=["emails"], status_code=201)
def ingest(payload: s.EmailIn, who: Principal = User, svc: MailFlowService = Service):
    result = svc.ingest(payload.model_dump(), who)
    return {"duplicate": result.duplicate, "email": result.email}


@router.post("/emails/import-eml", tags=["emails"], status_code=201)
def import_eml(
    raw: bytes = Body(..., media_type="message/rfc822"),
    who: Principal = User,
    svc: MailFlowService = Service,
):
    who.require("ingest")
    result = svc.ingest(parse_mime(raw), who, source="eml")
    return {"duplicate": result.duplicate, "email": result.email}


@router.post("/emails/import-samples", tags=["emails"])
def import_samples(who: Principal = User, svc: MailFlowService = Service):
    who.require("admin")
    return svc.ingest_from(FixtureAdapter(ROOT / "samples"), who)


@router.get("/emails", tags=["emails"])
def list_emails(
    category: Category | None = None,
    priority: Priority | None = None,
    queue: str | None = None,
    status: str | None = None,
    needs_human: bool | None = None,
    limit: int = 50,
    offset: int = 0,
    who: Principal = User,
    svc: MailFlowService = Service,
):
    rows = svc.list_emails(
        who,
        category=category,
        priority=priority,
        queue=queue,
        status=status,
        needs_human=needs_human,
    )
    start = max(offset, 0)
    return {"total": len(rows), "items": rows[start : start + min(max(limit, 1), 200)]}


@router.get("/emails/{email_id}", tags=["emails"])
def email_detail(email_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.email_detail(email_id, who)


@router.post("/emails/{email_id}/reprocess", tags=["emails"], response_model=Email)
def reprocess(email_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.reprocess(email_id, who)


@router.post("/emails/{email_id}/drafts", tags=["drafts"], status_code=201, response_model=Draft)
def create_draft(
    email_id: str, payload: s.DraftCreate, who: Principal = User, svc: MailFlowService = Service
):
    return svc.generate_draft(email_id, payload.tone, who)


@router.get("/drafts", tags=["drafts"], response_model=list[Draft])
def list_drafts(status: str | None = None, who: Principal = User, svc: MailFlowService = Service):
    return svc.list_drafts(who, status)


@router.get("/drafts/{draft_id}", tags=["drafts"], response_model=Draft)
def get_draft(draft_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.get(Draft, draft_id, who)


@router.patch("/drafts/{draft_id}", tags=["drafts"], response_model=Draft)
def edit_draft(
    draft_id: str, p: s.DraftEdit, who: Principal = User, svc: MailFlowService = Service
):
    return svc.edit_draft(draft_id, p.version, who, body=p.body, subject=p.subject)


@router.post("/drafts/{draft_id}/approve", tags=["approval"], response_model=Draft)
def approve(
    draft_id: str, p: s.DraftApprove, who: Principal = User, svc: MailFlowService = Service
):
    return svc.approve_draft(draft_id, p.version, who, p.acknowledge_warnings)


@router.post("/drafts/{draft_id}/reject", tags=["approval"], response_model=Draft)
def reject(
    draft_id: str, p: s.DraftDecision, who: Principal = User, svc: MailFlowService = Service
):
    return svc.reject_draft(draft_id, p.version, who, p.reason)


@router.post("/drafts/{draft_id}/cancel", tags=["approval"], response_model=Draft)
def cancel(
    draft_id: str, p: s.DraftDecision, who: Principal = User, svc: MailFlowService = Service
):
    return svc.cancel_draft(draft_id, p.version, who, p.reason)


@router.post("/drafts/{draft_id}/send", tags=["sending"], response_model=SendRecord)
def send(draft_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.send_draft(draft_id, who)


@router.post("/drafts/{draft_id}/resolve-send", tags=["sending"], response_model=Draft)
def resolve_send(
    draft_id: str, p: s.SendResolution, who: Principal = User, svc: MailFlowService = Service
):
    return svc.resolve_send(draft_id, p.delivered, who)


@router.get("/follow-ups", tags=["follow-ups"])
def follow_ups(state: str | None = None, who: Principal = User, svc: MailFlowService = Service):
    who.require("read")
    return svc.list_follow_ups(state)


@router.post("/follow-ups", tags=["follow-ups"], status_code=201, response_model=FollowUp)
def create_follow_up(p: s.FollowUpCreate, who: Principal = User, svc: MailFlowService = Service):
    return svc.create_follow_up(p.email_id, p.title, p.due_at, who)


@router.post("/follow-ups/sweep", tags=["follow-ups"])
def sweep(who: Principal = User, svc: MailFlowService = Service):
    return svc.sweep(who)


@router.post("/follow-ups/{follow_up_id}/complete", tags=["follow-ups"], response_model=FollowUp)
def complete(follow_up_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.set_follow_up_status(follow_up_id, "completed", who)


@router.post("/follow-ups/{follow_up_id}/cancel", tags=["follow-ups"], response_model=FollowUp)
def cancel_follow_up(follow_up_id: str, who: Principal = User, svc: MailFlowService = Service):
    return svc.set_follow_up_status(follow_up_id, "cancelled", who)


@router.get("/queues", tags=["routing"])
def queues(who: Principal = User, svc: MailFlowService = Service):
    return svc.queues(who)


@router.get("/rules", tags=["routing"])
def rules(who: Principal = User, svc: MailFlowService = Service):
    who.require("read")
    return {"default_queue": svc.rules.default_queue, "rules": svc.rules.rules}


@router.get("/audit", tags=["audit"], response_model=list[AuditEvent])
def audit(entity_id: str | None = None, who: Principal = User, svc: MailFlowService = Service):
    return svc.audit_log(who, entity_id)


@router.get("/analytics", tags=["analytics"])
def analytics(who: Principal = User, svc: MailFlowService = Service):
    return svc.analytics(who)
