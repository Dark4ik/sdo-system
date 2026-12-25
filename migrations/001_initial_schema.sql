-- 1. ДИАЛОГИ
CREATE TABLE conversations (
    id UUID PRIMARY KEY,
    user_identifier VARCHAR(255),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- 2. ВОПРОСЫ И ОТВЕТЫ
CREATE TABLE messages (
    id BIGSERIAL PRIMARY KEY,

    conversation_id UUID NOT NULL
        REFERENCES conversations(id)
        ON DELETE CASCADE,

    question TEXT NOT NULL,
    answer TEXT,

    method VARCHAR(100),
    confidence NUMERIC(6, 5),
    processing_time_ms INTEGER,

    status VARCHAR(30) NOT NULL DEFAULT 'completed',

    sources JSONB NOT NULL DEFAULT '[]'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_messages_confidence
        CHECK (
            confidence IS NULL
            OR confidence BETWEEN 0 AND 1
        ),

    CONSTRAINT chk_messages_processing_time
        CHECK (
            processing_time_ms IS NULL
            OR processing_time_ms >= 0
        )
);

CREATE INDEX ix_messages_created_at
    ON messages(created_at);

CREATE INDEX ix_messages_conversation_id
    ON messages(conversation_id);

CREATE INDEX ix_messages_status
    ON messages(status);


-- 3. ОЦЕНКИ ОТВЕТОВ
CREATE TABLE answer_feedback (
    id BIGSERIAL PRIMARY KEY,

    message_id BIGINT NOT NULL UNIQUE
        REFERENCES messages(id)
        ON DELETE CASCADE,

    rating VARCHAR(20) NOT NULL,
    comment TEXT,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT chk_feedback_rating
        CHECK (
            rating IN ('yes', 'partial', 'no')
        )
);


-- 4. ГОТОВЫЕ ВОПРОСЫ И ОТВЕТЫ
CREATE TABLE qa_pairs (
    id BIGSERIAL PRIMARY KEY,

    question TEXT NOT NULL,
    answer TEXT NOT NULL,

    keywords JSONB NOT NULL DEFAULT '[]'::jsonb,

    category VARCHAR(255),

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_qa_pairs_is_active
    ON qa_pairs(is_active);


-- 5. ДОКУМЕНТЫ СДО
CREATE TABLE documents (
    id BIGSERIAL PRIMARY KEY,

    filename VARCHAR(500) NOT NULL,
    file_path VARCHAR(1000) NOT NULL,

    file_hash VARCHAR(64) UNIQUE,

    version INTEGER NOT NULL DEFAULT 1,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);


-- 6. ВЛОЖЕНИЯ ОТВЕТОВ
CREATE TABLE message_attachments (
    id BIGSERIAL PRIMARY KEY,

    message_id BIGINT NOT NULL
        REFERENCES messages(id)
        ON DELETE CASCADE,

    attachment_type VARCHAR(30) NOT NULL,

    caption TEXT,
    caption_number VARCHAR(100),

    file_path VARCHAR(1000),

    content JSONB,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX ix_attachments_message_id
    ON message_attachments(message_id);


-- 7. АДМИНИСТРАТОРЫ
CREATE TABLE admin_users (
    id BIGSERIAL PRIMARY KEY,

    username VARCHAR(150) NOT NULL UNIQUE,

    password_hash VARCHAR(255) NOT NULL,

    is_active BOOLEAN NOT NULL DEFAULT TRUE,

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);