from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict
from contextlib import asynccontextmanager

from services.agent import generate_stream
from pipelines.ingest_pipeline import ingest_from_json

WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 向量在 data/qdrant_storage。摘要一致时只核对，不再重算。
    ingest_from_json("data/parsed_manual.json")
    yield

app = FastAPI(lifespan=lifespan)

app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class ChatRequest(BaseModel):
    messages: List[Dict[str, str]]
    role: str = "employee"

@app.get("/")
def index():
    return FileResponse(WEB_INDEX)


@app.post("/api/chat")
async def chat(req: ChatRequest):
    return StreamingResponse(generate_stream(req.messages, req.role), media_type="text/event-stream")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)