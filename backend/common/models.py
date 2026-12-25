
import uuid

from sqlalchemy import (
    Column,
    BigInteger,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    Numeric,
    UniqueConstraint,
    Index,
    func
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship

from backend.common.database import Base


class Conversation(Base):
    """
    Диалоги пользователей.
    """

    __tablename__ = "conversations"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    user_identifier = Column(
        String(255),
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    messages = relationship(
        "Message",
        back_populates="conversation"
    )


class Message(Base):
    """
    Вопрос пользователя и сформированный ответ.
    Одна запись соответствует одному вопросу.
    """

    __tablename__ = "messages"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False
    )

    question = Column(
        Text,
        nullable=False
    )

    answer = Column(
        Text,
        nullable=True
    )

    method = Column(
        String(100),
        nullable=True
    )

    confidence = Column(
        Numeric(6, 5),
        nullable=True
    )

    processing_time_ms = Column(
        Integer,
        nullable=True
    )

    status = Column(
        String(30),
        nullable=False,
        default="completed"
    )

    sources = Column(
        JSONB,
        nullable=False,
        default=list
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    conversation = relationship(
        "Conversation",
        back_populates="messages"
    )

    feedback = relationship(
        "AnswerFeedback",
        back_populates="message",
        uselist=False,
        cascade="all, delete-orphan"
    )

    attachments = relationship(
        "MessageAttachment",
        back_populates="message",
        cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index(
            "ix_messages_created_at",
            "created_at"
        ),
        Index(
            "ix_messages_conversation_id",
            "conversation_id"
        ),
        Index(
            "ix_messages_status",
            "status"
        ),
    )


class AnswerFeedback(Base):
    """
    Оценка ответа пользователем.
    """

    __tablename__ = "answer_feedback"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    message_id = Column(
        BigInteger,
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )

    rating = Column(
        String(20),
        nullable=False
    )

    comment = Column(
        Text,
        nullable=True
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    message = relationship(
        "Message",
        back_populates="feedback"
    )


class QAPair(Base):
    """
    Готовые вопросы и ответы вместо Excel.
    """

    __tablename__ = "qa_pairs"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    question = Column(
        Text,
        nullable=False
    )

    answer = Column(
        Text,
        nullable=False
    )

    keywords = Column(
        JSONB,
        nullable=False,
        default=list
    )

    category = Column(
        String(255),
        nullable=True
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        Index(
            "ix_qa_pairs_is_active",
            "is_active"
        ),
    )


class Document(Base):
    """
    Документы СДО, используемые для поиска.
    """

    __tablename__ = "documents"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    filename = Column(
        String(500),
        nullable=False
    )

    file_path = Column(
        String(1000),
        nullable=False
    )

    file_hash = Column(
        String(64),
        nullable=True,
        unique=True
    )

    version = Column(
        Integer,
        nullable=False,
        default=1
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )


class MessageAttachment(Base):
    """
    Таблицы, рисунки и другие объекты,
    связанные с ответом.
    """

    __tablename__ = "message_attachments"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    message_id = Column(
        BigInteger,
        ForeignKey("messages.id", ondelete="CASCADE"),
        nullable=False
    )

    attachment_type = Column(
        String(30),
        nullable=False
    )

    caption = Column(
        Text,
        nullable=True
    )

    caption_number = Column(
        String(100),
        nullable=True
    )

    file_path = Column(
        String(1000),
        nullable=True
    )

    content = Column(
        JSONB,
        nullable=True
    )

    metadata_json = Column(
        JSONB,
        nullable=False,
        default=dict
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )

    message = relationship(
        "Message",
        back_populates="attachments"
    )

    __table_args__ = (
        Index(
            "ix_attachments_message_id",
            "message_id"
        ),
    )


class AdminUser(Base):
    """
    Администраторы системы.
    """

    __tablename__ = "admin_users"

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True
    )

    username = Column(
        String(150),
        nullable=False,
        unique=True
    )

    password_hash = Column(
        String(255),
        nullable=False
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
