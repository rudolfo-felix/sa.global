from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from typing import Any, Literal, Union, Annotated
from . import config
from .db import operational_db
from .agent import make_graph, resume_confirmation, MAX_CONTEXT_CHARS

@asynccontextmanager
async def lifespan(app: FastAPI):
    operational_db()
    app.state.graph=make_graph()
    yield

app=FastAPI(title="Resourcing Assistant API",version="1.0.0",lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1):517[0-9]$",
    allow_credentials=False,
    allow_methods=["GET","POST"],
    allow_headers=["Content-Type"],
)

class MessageRequest(BaseModel): text: str=Field(min_length=1,max_length=4000)
class ConfirmRequest(BaseModel): action_id: str=Field(min_length=1); decision: Literal["approve","reject"]
class TextBlock(BaseModel): type: Literal["text"]; text: str
class TableBlock(BaseModel): type: Literal["table"]; title: str; columns: list[str]; rows: list[list[Any]]
class SqlBlock(BaseModel): type: Literal["sql"]; query: str; parameters: dict[str,Any]
class ConfirmationBlock(BaseModel): type: Literal["confirmation"]; action_id: str; title: str; fields: dict[str,Any]
ResponseBlock=Annotated[Union[TextBlock,TableBlock,SqlBlock,ConfirmationBlock],Field(discriminator="type")]
class ThreadCreated(BaseModel): thread_id: str
class BlocksResponse(BaseModel): thread_id: str; blocks: list[ResponseBlock]
class MessageRecord(BaseModel): role: str; text: str | None=None; blocks: list[ResponseBlock] | None=None
class ThreadResponse(BaseModel): thread_id: str; messages: list[MessageRecord]; pending_action: dict[str,Any] | None=None
class BookingResult(BaseModel): decision: str; action_id: str; status: str; booking_id: int | None=None
class ConfirmResponse(BaseModel): thread_id: str; result: BookingResult
class HealthResponse(BaseModel): status: str

@app.post("/threads",status_code=201,response_model=ThreadCreated)
def create_thread():
    import uuid
    thread_id=str(uuid.uuid4())
    app.state.graph.update_state({"configurable":{"thread_id":thread_id}},{"messages":[],"pending_action":None})
    return {"thread_id":thread_id}

@app.post("/threads/{thread_id}/messages",response_model=BlocksResponse)
def send_message(thread_id: str, request: MessageRequest):
    cfg={"configurable":{"thread_id":thread_id}}
    try:
        prior=app.state.graph.get_state(cfg)
        if not prior.values and not prior.config: raise LookupError
        state=prior.values
        pending=state.get("pending_action")
        if pending:
            return {"thread_id":thread_id,"blocks":[{"type":"confirmation","action_id":pending["action_id"],"title":"Pending confirmation","fields":{k:pending[k] for k in ["person","engagement","start","display_end","hours"]}}]}
        messages=state.get("messages",[])
        previous_user_turns=[m.get("text","") for m in messages if m.get("role")=="user" and m.get("text")]
        compact_context=previous_user_turns[-1][-MAX_CONTEXT_CHARS:] if previous_user_turns else ""
        result=app.state.graph.invoke({"user_message":request.text,"context":compact_context,"messages":messages,"thread_id":thread_id},{**cfg,"recursion_limit":20})
        blocks=result.get("blocks",[])
        app.state.graph.update_state(cfg,{"messages":messages+[{"role":"user","text":request.text},{"role":"assistant","blocks":blocks}],"thread_id":thread_id})
        return {"thread_id":thread_id,"blocks":blocks}
    except LookupError: raise HTTPException(404,"Unknown thread")
    except RuntimeError as exc: raise HTTPException(503,str(exc))

@app.post("/threads/{thread_id}/confirm",response_model=ConfirmResponse)
def confirm(thread_id: str, request: ConfirmRequest):
    try:
        result=resume_confirmation(app.state.graph,thread_id,request.action_id,request.decision)
        cfg={"configurable":{"thread_id":thread_id}}
        state=app.state.graph.get_state(cfg).values
        messages=list(state.get("messages",[]))
        status=result.get("status","resolved")
        text=f"Soft booking {status}."+(f" Booking ID: {result['booking_id']}." if result.get("booking_id") else "")
        terminal_block={"type":"text","text":text}
        replaced=False
        for index in range(len(messages)-1,-1,-1):
            message=messages[index]
            if message.get("role")!="assistant": continue
            blocks=message.get("blocks",[])
            if any(block.get("type")=="confirmation" and block.get("action_id")==request.action_id for block in blocks):
                messages[index]={**message,"blocks":[terminal_block if block.get("type")=="confirmation" and block.get("action_id")==request.action_id else block for block in blocks]}
                replaced=True
                break
        if not replaced and not any(any(block.get("type")=="text" and block.get("text")==text for block in message.get("blocks",[])) for message in messages if message.get("role")=="assistant"):
            messages.append({"role":"assistant","blocks":[terminal_block]})
        app.state.graph.update_state(cfg,{"messages":messages,"pending_action":None})
        return {"thread_id":thread_id,"result":result}
    except LookupError as exc: raise HTTPException(409,str(exc))
    except ValueError as exc: raise HTTPException(409,str(exc))

@app.get("/threads/{thread_id}",response_model=ThreadResponse)
def get_thread(thread_id: str):
    try:
        state=app.state.graph.get_state({"configurable":{"thread_id":thread_id}})
        if not state.values and not state.config: raise LookupError
        return {"thread_id":thread_id,"messages":state.values.get("messages",[]),"pending_action":state.values.get("pending_action")}
    except LookupError: raise HTTPException(404,"Unknown thread")

@app.get("/health",response_model=HealthResponse)
def health(): return {"status":"ok"}

