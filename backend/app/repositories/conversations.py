"""Workspace-scoped repository for AI chat sessions and conversation messages."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.models.conversation import Conversation, Message
from app.repositories.base import atomic_write
from app.schemas.memory import ConversationCreate, MessageCreate


class ConversationRepository:
    """Data access for ``conversations`` and ``messages`` scoped by ``workspace_id``."""

    def create_conversation(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        payload: ConversationCreate,
        commit: bool = True,
    ) -> Conversation:
        now = utcnow()
        conversation = Conversation(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            title=payload.title,
            external_session_id=payload.external_session_id,
            model_name=payload.model_name,
            metadata_json=dict(payload.metadata_json),
            created_at=now,
            updated_at=now,
        )
        with atomic_write(session, commit=commit):
            session.add(conversation)
            session.flush()
        return conversation

    def get_conversation(
        self, session: Session, *, workspace_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> Conversation:
        conversation = session.execute(
            select(Conversation).where(
                Conversation.id == conversation_id,
                Conversation.workspace_id == workspace_id,
            )
        ).scalar_one_or_none()
        if conversation is None:
            raise NotFoundError("Conversation not found.")
        return conversation

    def list_conversations(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Conversation]:
        return list(
            session.execute(
                select(Conversation)
                .where(Conversation.workspace_id == workspace_id)
                .order_by(Conversation.updated_at.desc(), Conversation.id)
                .limit(limit)
                .offset(offset)
            )
            .scalars()
            .all()
        )

    def count_conversations(self, session: Session, *, workspace_id: uuid.UUID) -> int:
        return int(
            session.scalar(
                select(func.count(Conversation.id)).where(
                    Conversation.workspace_id == workspace_id
                )
            )
            or 0
        )

    def append_message(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        payload: MessageCreate,
        commit: bool = True,
    ) -> Message:
        now = utcnow()
        with atomic_write(session, commit=commit):
            conversation = session.execute(
                select(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.workspace_id == workspace_id,
                )
                .with_for_update()
            ).scalar_one_or_none()
            if conversation is None:
                raise NotFoundError("Conversation not found.")

            max_seq = session.execute(
                select(func.coalesce(func.max(Message.sequence_number), 0)).where(
                    Message.conversation_id == conversation_id,
                    Message.workspace_id == workspace_id,
                )
            ).scalar_one()

            message = Message(
                id=uuid.uuid4(),
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                sequence_number=int(max_seq) + 1,
                role=payload.role.value,
                content=payload.content,
                source_id=payload.source_id,
                retrieved_memory_ids=list(payload.retrieved_memory_ids),
                decision_summary=dict(payload.decision_summary),
                created_at=now,
            )
            session.add(message)
            session.execute(
                update(Conversation)
                .where(
                    Conversation.id == conversation_id,
                    Conversation.workspace_id == workspace_id,
                )
                .values(updated_at=now)
            )
            session.flush()
        return message

    def list_messages(
        self,
        session: Session,
        *,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> list[Message]:
        self.get_conversation(
            session, workspace_id=workspace_id, conversation_id=conversation_id
        )
        return list(
            session.execute(
                select(Message)
                .where(
                    Message.workspace_id == workspace_id,
                    Message.conversation_id == conversation_id,
                )
                .order_by(Message.sequence_number.asc())
            )
            .scalars()
            .all()
        )
