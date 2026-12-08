"""Поддельный сервер GigaChat для тестов: повторяет протокол (OAuth + chat/completions), без сети и ключей."""
import json
import re
import time
from fastapi import FastAPI, Header, HTTPException, Request

app = FastAPI()
STATE = {"mode": "ok", "calls": 0}


@app.post("/api/v2/oauth")
async def oauth(request: Request, authorization: str = Header(None), rquid: str = Header(None)):
    if not authorization or not authorization.startswith("Basic ") or not rquid:
        raise HTTPException(400, "bad auth")
    if authorization == "Basic BADKEY":
        raise HTTPException(401, "bad key")
    return {"access_token": "fake-token", "expires_at": int((time.time() + 1800) * 1000)}


@app.post("/api/v1/chat/completions")
async def chat(request: Request, authorization: str = Header(None)):
    if authorization != "Bearer fake-token":
        raise HTTPException(401, "no token")
    STATE["calls"] += 1
    body = await request.json()
    user = body["messages"][-1]["content"]
    if STATE["mode"] == "garbage" and STATE["calls"] == 1:
        return {"choices": [{"message": {"content": "Конечно! Вот мой анализ: всё хорошо."}}]}
    if STATE["mode"] == "fenced":
        from app.ai.providers import MockProvider
        text = "```json\n" + MockProvider().complete("", user) + "\n```"
        return {"choices": [{"message": {"content": text}}]}
    if STATE["mode"] == "quota":
        raise HTTPException(402, "no tokens")
    from app.ai.providers import MockProvider
    return {"choices": [{"message": {"content": MockProvider().complete("", user)}}]}
