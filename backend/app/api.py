from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from . import config
from .db import operational_db
from .agent import make_graph, confirm_action

@asynccontextmanager
async def lifespan(app: FastAPI):
    operational_db()
    app.state.graph=make_graph()
    yield

app=FastAPI(title="Resourcing Assistant API",version="1.0.0",lifespan=lifespan)

class MessageRequest(BaseModel): text: str=Field(min_length=1,max_length=4000)
class ConfirmRequest(BaseModel): action_id: str; decision: str

@app.post("/threads",status_code=201)
def create_thread():
    import uuid
    thread_id=str(uuid.uuid4())
    app.state.graph.update_state({"configurable":{"thread_id":thread_id}},{"messages":[],"pending_action":None})
    return {"thread_id":thread_id}

@app.post("/threads/{thread_id}/messages")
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
        result=app.state.graph.invoke({"user_message":request.text,"context":str(messages[-4:]),"messages":messages,"thread_id":thread_id},{**cfg,"recursion_limit":20})
        blocks=result.get("blocks",[])
        app.state.graph.update_state(cfg,{"messages":messages+[{"role":"user","text":request.text},{"role":"assistant","blocks":blocks}],"thread_id":thread_id})
        return {"thread_id":thread_id,"blocks":blocks}
    except LookupError: raise HTTPException(404,"Unknown thread")
    except RuntimeError as exc: raise HTTPException(503,str(exc))

@app.post("/threads/{thread_id}/confirm")
def confirm(thread_id: str, request: ConfirmRequest):
    if request.decision not in ("approve","reject"): raise HTTPException(422,"decision must be approve or reject")
    try:
        result=confirm_action(thread_id,request.action_id,request.decision)
        cfg={"configurable":{"thread_id":thread_id}}
        app.state.graph.update_state(cfg,{"pending_action":None,"messages":[{"role":"assistant","blocks":[{"type":"text","text":f"Booking {result['status']}."}]}]})
        return {"thread_id":thread_id,"result":result}
    except LookupError as exc: raise HTTPException(409,str(exc))
    except ValueError as exc: raise HTTPException(409,str(exc))

@app.get("/threads/{thread_id}")
def get_thread(thread_id: str):
    try:
        state=app.state.graph.get_state({"configurable":{"thread_id":thread_id}})
        if not state.values and not state.config: raise LookupError
        return {"thread_id":thread_id,"messages":state.values.get("messages",[]),"pending_action":state.values.get("pending_action")}
    except LookupError: raise HTTPException(404,"Unknown thread")

@app.get("/health")
def health(): return {"status":"ok"}

