"""Day 15：只供 Spring Boot 管理代理调用的知识库管理接口。

这里不接收浏览器 JWT，也不从请求体接收 user_id。唯一入口凭据是
X-Agent-Internal-Token，与浏览器 JWT 完全分离；Spring 已经先完成 JWT 验签和
AdminInterceptor 的数据库角色校验。普通用户 JWT 直接调用这里没有这个凭据 -> 403。
"""
from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import config, knowledge_admin

router = APIRouter(prefix="/internal/admin/knowledge", tags=["internal-knowledge"])


def require_admin_service(
    token: Annotated[str | None, Header(alias="X-Agent-Internal-Token")] = None,
) -> None:
    expected = config.KNOWLEDGE_ADMIN_TOKEN
    if not expected or token is None or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="内部管理接口凭据无效")


router.dependencies.append(Depends(require_admin_service))


class DocumentCreateRequest(BaseModel):
    filename: str
    content: str


class DocumentUpdateRequest(BaseModel):
    content: str


def _raise(exc: knowledge_admin.KnowledgeAdminError):
    raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None


@router.get("/documents")
def list_documents() -> dict:
    return knowledge_admin.list_state()


@router.post("/documents", status_code=201)
def create_document(req: DocumentCreateRequest) -> dict:
    try:
        return knowledge_admin.create_document(req.filename, req.content)
    except knowledge_admin.KnowledgeAdminError as exc:
        _raise(exc)


@router.get("/documents/{doc_id}")
def get_document(doc_id: str) -> dict:
    try:
        return knowledge_admin.get_document(doc_id)
    except knowledge_admin.KnowledgeAdminError as exc:
        _raise(exc)


@router.put("/documents/{doc_id}")
def update_document(doc_id: str, req: DocumentUpdateRequest) -> dict:
    try:
        return knowledge_admin.update_document(doc_id, req.content)
    except knowledge_admin.KnowledgeAdminError as exc:
        _raise(exc)


@router.post("/rebuilds", status_code=202)
def create_rebuild():
    try:
        return knowledge_admin.enqueue_rebuild()
    except knowledge_admin.RebuildConflict as exc:
        return JSONResponse(
            status_code=409,
            content={"detail": exc.detail, "task": exc.task},
        )
    except knowledge_admin.KnowledgeAdminError as exc:
        _raise(exc)


@router.get("/rebuilds/{task_id}")
def get_rebuild(task_id: str) -> dict:
    task = knowledge_admin.get_task(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="知识库重建任务不存在")
    return task
