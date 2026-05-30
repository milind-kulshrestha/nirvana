"""Memory routes — surfaces session memory + scoped facts for the thread-memory drawer."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.auth import get_current_user
from app.models.user import User
from app.models.conversation import Conversation
from app.models.memory_fact import MemoryFact

router = APIRouter()


def _get_owned_conversation(conv_id: int, user_id: int, db: Session) -> Conversation:
    conv = db.query(Conversation).filter(
        Conversation.id == conv_id,
        Conversation.user_id == user_id,
    ).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conv


@router.get("/conversations/{conv_id}")
async def get_conversation_memory(
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the thread's session_memory and the MemoryFacts scoped to it."""
    conv = _get_owned_conversation(conv_id, current_user.id, db)

    facts = db.query(MemoryFact).filter(
        MemoryFact.user_id == current_user.id,
        MemoryFact.conversation_id == conv_id,
    ).order_by(MemoryFact.created_at.desc()).all()

    return {
        "session_memory": conv.session_memory,
        "facts": [
            {
                "id": f.id,
                "fact_type": f.fact_type,
                "content": f.content,
                "confidence": f.confidence,
                "created_at": f.created_at.isoformat(),
            }
            for f in facts
        ],
    }


@router.delete("/conversations/{conv_id}/session-memory", status_code=204)
async def clear_session_memory(
    conv_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Reset conversation.session_memory to null."""
    conv = _get_owned_conversation(conv_id, current_user.id, db)
    conv.session_memory = None
    db.commit()
    return None


@router.delete("/facts")
async def delete_all_facts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Clear every MemoryFact for the current user.

    Used by Settings → Privacy & Memory's "Clear all memory facts" button.
    """
    deleted = (
        db.query(MemoryFact)
        .filter(MemoryFact.user_id == current_user.id)
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"deleted": deleted}


@router.delete("/facts/{fact_id}", status_code=204)
async def delete_fact(
    fact_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a single MemoryFact owned by the current user."""
    fact = db.query(MemoryFact).filter(
        MemoryFact.id == fact_id,
        MemoryFact.user_id == current_user.id,
    ).first()
    if not fact:
        raise HTTPException(status_code=404, detail="Fact not found")
    db.delete(fact)
    db.commit()
    return None
