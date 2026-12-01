"""
End-to-End Integration Test for DocuMind AI API flows.
Uses an isolated in-memory SQLite database and in-memory Qdrant store
to validate signup, password reset, login, upload, ingestion, retry,
download, RAG chat, SSE streaming, and document deletion cleanly offline.
"""
import os
import sys
import uuid

os.environ["TESTING"] = "1"
os.environ["ENVIRONMENT"] = "development"

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import pytest
from fastapi import BackgroundTasks, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from qdrant_client import QdrantClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as dbmod
import app.api.routes_auth as rauth
import app.api.routes_chat as rchat
import app.api.routes_documents as rdocs
from app.models.document import Document, DocumentFile, DocumentStatus
from app.schemas.auth import ResetPasswordRequest, SignupRequest
from app.schemas.chat import AskRequest
from app.services import auth_service, embedding_service, knowledge_graph, vector_store
from app.services.storage_service import LocalStorageService


def test_full_recruiter_e2e_flow(monkeypatch, tmp_path):
    mem_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    mem_session = sessionmaker(autocommit=False, autoflush=False, bind=mem_engine)

    monkeypatch.setattr(dbmod, "engine", mem_engine)
    monkeypatch.setattr(dbmod, "SessionLocal", mem_session)
    monkeypatch.setattr(rdocs, "SessionLocal", mem_session)
    monkeypatch.setattr(rchat, "SessionLocal", mem_session)

    dbmod.Base.metadata.create_all(bind=mem_engine)

    local_storage = LocalStorageService(upload_dir=str(tmp_path))
    monkeypatch.setattr(rdocs, "get_storage_service", lambda: local_storage)

    # Disable outbound LLM / FastEmbed downloads so test runs deterministically offline
    monkeypatch.setattr(knowledge_graph.settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(knowledge_graph.settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(
        embedding_service,
        "embed_texts",
        lambda texts, task_type="RETRIEVAL_DOCUMENT": [[0.1] * 384 for _ in texts],
    )
    monkeypatch.setattr(embedding_service, "embed_query", lambda text: [0.1] * 384)
    monkeypatch.setattr(vector_store, "_client", QdrantClient(":memory:"))

    db = mem_session()
    try:
        # 1. Signup
        email = f"recruiter_{uuid.uuid4().hex[:6]}@example.com"
        signup_res = rauth.signup(
            SignupRequest(email=email, password="Password123!", full_name="Recruiter"),
            db=db,
        )
        assert signup_res.access_token

        # 2. Forgot password reset & login with new password
        reset_res = rauth.reset_password(
            ResetPasswordRequest(email=email, new_password="NewPassword123!"),
            db=db,
        )
        assert "reset" in reset_res["message"].lower()

        login_res = rauth.login(
            OAuth2PasswordRequestForm(username=email, password="NewPassword123!"),
            db=db,
        )
        assert login_res.access_token

        user = auth_service.authenticate_user(db, email, "NewPassword123!")
        assert user is not None

        # 3. Create uploaded document & run ingestion pipeline
        content = (
            b"# DocuMind Architecture\n\n"
            b"DocuMind AI uses FastAPI, Neon PostgreSQL, Qdrant Cloud, and NetworkX."
        )
        doc_id = uuid.uuid4()
        file_path = local_storage.save(str(doc_id), "md", content)
        doc = Document(
            id=doc_id,
            user_id=user.id,
            filename="overview.md",
            file_type="md",
            file_path=file_path,
            file_size_bytes=len(content),
            status=DocumentStatus.PENDING,
        )
        doc_file = DocumentFile(document_id=doc_id, file_data=content)
        db.add(doc)
        db.add(doc_file)
        db.commit()

        rdocs.process_document(str(doc_id))
        db.expire_all()
        doc_ready = rdocs.get_document(doc_id, db=db, current_user=user)
        assert doc_ready.status == DocumentStatus.READY
        assert doc_ready.chunk_count >= 1

        # 4. Retry ingestion flow
        bg = BackgroundTasks()
        retry_res = rdocs.retry_document(doc_id, background_tasks=bg, db=db, current_user=user)
        assert retry_res.status == DocumentStatus.PENDING
        assert len(bg.tasks) == 1
        rdocs.process_document(str(doc_id))
        db.expire_all()
        assert rdocs.get_document(doc_id, db=db, current_user=user).status == DocumentStatus.READY

        # 5. Download / preview document (including DB re-materialization fallback)
        local_storage.delete(doc_ready.file_path)
        download_resp = rdocs.download_document(doc_id, db=db, current_user=user)
        assert download_resp.body == content

        # 6. Chat Ask & SSE Streaming
        ask_resp = rchat.ask(
            AskRequest(question="What does DocuMind use?", document_id=doc_id),
            db=db,
            current_user=user,
        )
        assert ask_resp.message.content
        assert len(ask_resp.message.citations) >= 1
        conv_id = ask_resp.conversation_id

        stream_resp = rchat.ask_stream(
            AskRequest(
                question="Summarize this document",
                document_id=doc_id,
                conversation_id=conv_id,
            ),
            db=db,
            current_user=user,
        )
        assert stream_resp.media_type == "text/event-stream"

        from app.services.rag_service import stream_answer_question
        stream_citations, token_gen = stream_answer_question(
            question="Summarize this document",
            user_id=str(user.id),
            document_id=str(doc_id),
            has_documents=True,
        )
        assert len(stream_citations) >= 1
        assert len("".join(token_gen)) > 0

        # 7. Delete document (with linked conversation) & verify 404 thereafter
        rdocs.delete_document(doc_id, db=db, current_user=user)
        with pytest.raises(HTTPException) as exc_get:
            rdocs.get_document(doc_id, db=db, current_user=user)
        assert exc_get.value.status_code == 404

        with pytest.raises(HTTPException) as exc_retry:
            rdocs.retry_document(doc_id, background_tasks=BackgroundTasks(), db=db, current_user=user)
        assert exc_retry.value.status_code == 404

        # Conversation remains accessible with detached document_id
        conv = rchat.get_conversation(conv_id, db=db, current_user=user)
        assert conv.document_id is None
    finally:
        db.close()
        vector_store._client = None
