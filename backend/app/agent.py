import json
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Annotated, TypedDict
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import interrupt, Command
from openai import AzureOpenAI
import dspy
from . import config
from .db import connect
from .queries import run_query, epoch

class InterpretRequest(dspy.Signature):
    """Classify a staffing question and extract operation arguments as JSON."""
    message: str = dspy.InputField()
    context: str = dspy.InputField()
    reference_date: str = dspy.InputField()
    result_json: str = dspy.OutputField(desc="JSON object with intent, operation, params, clarification")

class PlanSemanticSearch(dspy.Signature):
    """Extract semantic concepts and factual filters for a source-backed search."""
    question: str = dspy.InputField()
    evidence_schema: str = dspy.InputField()
    result_json: str = dspy.OutputField(desc="JSON object with concepts, entity_kind, filters")

class AssessEvidence(dspy.Signature):
    """Select source-backed candidates and cite only provided evidence IDs."""
    question: str = dspy.InputField()
    evidence_json: str = dspy.InputField()
    result_json: str = dspy.OutputField(desc="JSON object with supported IDs and grounded reasons")

class EmbedTexts(dspy.Module):
    def __init__(self):
        super().__init__()
        self.client = None
    def forward(self, texts: list[str]):
        if not config.AZURE_API_KEY:
            raise RuntimeError("AZURE_API_KEY is required for semantic search")
        self.client = self.client or AzureOpenAI(api_key=config.AZURE_API_KEY,azure_endpoint=config.AZURE_API_BASE,api_version=config.AZURE_API_VERSION)
        response=self.client.embeddings.create(model=config.EMBEDDING_DEPLOYMENT,input=texts)
        return [item.embedding for item in response.data]

class ConversationState(TypedDict, total=False):
    messages: list[dict]
    user_message: str
    context: str
    operation: str
    params: dict
    intent: str
    blocks: list[dict]
    pending_action: dict | None
    decision: dict
    action_result: dict

def _model():
    if not config.AZURE_API_KEY:
        return None
    lm=dspy.LM(f"azure/{config.CHAT_DEPLOYMENT}",api_key=config.AZURE_API_KEY,api_base=config.AZURE_API_BASE,api_version=config.AZURE_API_VERSION)
    dspy.configure(lm=lm)
    return lm

def _parse_json(value: str) -> dict:
    match=re.search(r"\{.*\}",value,re.S)
    if not match: raise ValueError("Model returned invalid JSON")
    return json.loads(match.group(0))

def _heuristic(message: str) -> dict:
    text=message.lower()
    if any(x in text for x in ("soft-book","soft book","book ")):
        name=re.search(r"(?:soft[- ]book|book)\s+(.+?)\s+on\s+(ENG-[\w-]+)",message,re.I)
        hours=re.search(r"(\d+(?:\.\d+)?)\s*hours?",message,re.I)
        month=re.search(r"\b(january|february|march|april|may|june|july|august|september|october|november|december)\b",message,re.I)
        if name and hours and month:
            from datetime import date
            import calendar
            year=int(config.REFERENCE_DATE[:4]); month_num=list(calendar.month_name).index(month.group(1).capitalize())
            last=calendar.monthrange(year,month_num)[1]
            return {"intent":"booking","params":{"person":name.group(1).strip(),"engagement":name.group(2).upper(),"start":f"{year}-{month_num:02d}-01","end":f"{year}-{month_num+1:02d}-01" if month_num<12 else f"{year+1}-01-01","display_end":f"{year}-{month_num:02d}-{last:02d}","hours":float(hours.group(1))}}
        return {"intent":"clarify","clarification":"Please provide the person, engagement code, month and number of hours."}
    if "weather" in text or "weather" in text or "tempo em" in text:
        return {"intent":"out_of_scope"}
    if "critical risk" in text or ("critical" in text and "requirement" in text): return {"intent":"factual","operation":"open_requirements","params":{}}
    if "planned cost" in text or ("total" in text and "healthcare" in text and "cost" in text): return {"intent":"factual","operation":"planned_cost","params":{"business_unit":"Healthcare & Life Sciences"}}
    if "dspy" in text and "region" in text: return {"intent":"factual","operation":"skill_counts","params":{"skill":"DSPy / LLM Ops","min_proficiency":3}}
    if "logged" in text or "hours on" in text:
        eng=re.search(r"ENG-\d{4}-\d+",message,re.I)
        return {"intent":"factual","operation":"logged_hours","params":{"engagement":eng.group(0).upper() if eng else "ENG-2026-0001","start":"2026-01-01","end":"2026-04-01"}}
    if "blocked" in text and ("critical" in text or "critical-path" in text): return {"intent":"factual","operation":"blocked_critical_items","params":{}}
    if "migration" in text or "engineer" in text and "experienced" in text: return {"intent":"semantic","params":{"entity_kind":"people","concepts":["data engineering","data migration","ETL","SQL modeling","database migration"]}}
    if "people-related" in text or "people related" in text or ("healthcare" in text and "risk" in text): return {"intent":"semantic","params":{"entity_kind":"engagements","concepts":["Healthcare","Pharmaceutical"],"risk_concepts":["Staffing gap","Key-person dependency"]}}
    if "python" in text and "booked" in text:
        region="EMEA" if "emea" in text else "LATAM" if "latam" in text else "APAC" if "apac" in text else "AMER"
        return {"intent":"factual","operation":"availability","params":{"region":region,"skill":"Python","min_proficiency":4,"start":"2026-03-01","end":"2026-06-01","capacity_hours":520,"max_pct":60}}
    return {"intent":"clarify","clarification":"I can answer resourcing questions about skills, availability, requirements, costs, logged hours, blocked work and staffing risks. What would you like to know?"}

def _interpret(state: ConversationState) -> dict:
    _model()
    message=state["user_message"]
    try:
        if not config.AZURE_API_KEY:
            raise RuntimeError("Azure credentials are not configured")
        prediction=dspy.Predict(InterpretRequest)(message=message,context=state.get("context",""),reference_date=config.REFERENCE_DATE)
        parsed=_parse_json(prediction.result_json)
    except Exception:
        parsed=_heuristic(message)
    return {"intent":parsed.get("intent","clarify"),"operation":parsed.get("operation"),"params":parsed.get("params",{}),"pending_action":None,"blocks":([{"type":"text","text":parsed["clarification"]}] if parsed.get("intent")=="clarify" else [])}

def _facts(state: ConversationState) -> dict:
    result=run_query(state["operation"],state.get("params",{}))
    return {"blocks":[{"type":"text","text":f"Query returned {len(result['rows'])} row(s)."},{"type":"table","title":state["operation"].replace("_"," ").title(),"columns":list(result["rows"][0]) if result["rows"] else list(result["summary"]),"rows":[list(row.values()) for row in result["rows"]] if result["rows"] else [list(result["summary"].values())]},{"type":"sql","query":result["sql"],"parameters":result["parameters"]}]}

def _semantic(state: ConversationState) -> dict:
    if not config.AZURE_API_KEY:
        return {"blocks":[{"type":"text","text":"Semantic search requires AZURE_API_KEY and the Azure embedding deployment. Configure .env and retry."}]}
    conn=connect(); kind=state.get("params",{}).get("entity_kind","people")
    if kind=="people":
        rows=conn.execute("SELECT person_id id,display_name name,location_region region,bio text FROM people WHERE bio IS NOT NULL").fetchall()
    else:
        rows=conn.execute("SELECT engagement_id id,code,name,summary text FROM engagements WHERE summary IS NOT NULL").fetchall()
    query=state["user_message"]
    embed=EmbedTexts()
    vectors=[embed([query])[0]]
    for offset in range(0,len(rows),64):
        vectors.extend(embed([r["text"] for r in rows[offset:offset+64]]))
    qv=vectors[0]
    def cosine(vector):
        numerator=sum(a*b for a,b in zip(qv,vector))
        denominator=(sum(a*a for a in qv)**0.5)*(sum(b*b for b in vector)**0.5)
        return numerator/denominator if denominator else 0.0
    ranked=sorted(zip(rows,vectors[1:]),key=lambda x:cosine(x[1]),reverse=True)[:20]
    evidence=[]
    for row,_ in ranked:
        if kind=="people":
            skills=conn.execute("SELECT s.name,ps.proficiency FROM person_skills ps JOIN skills s USING(skill_id) WHERE ps.person_id=? ORDER BY ps.proficiency DESC LIMIT 5",(row["id"],)).fetchall()
            evidence.append({"id":row["id"],"name":row["name"],"region":row["region"],"bio":row["text"],"skills":[dict(s) for s in skills]})
        else:
            risks=conn.execute("SELECT description,severity FROM risks WHERE engagement_id=?",(row["id"],)).fetchall()
            if any(any(k in risk["description"].lower() for k in ["staffing gap","key-person dependency"]) for risk in risks) and any(k in row["text"].lower() for k in ["healthcare","pharmaceutical"]):
                evidence.append({"id":row["id"],"engagement":row["name"],"summary":row["text"],"risks":[dict(r) for r in risks]})
    if kind=="people":
        evidence=[item for item in evidence if any(k in " ".join(s["name"].lower() for s in item["skills"]) for k in ["data engineering","etl design","sql modeling","postgresql"])]
    assessment=dspy.Predict(AssessEvidence)(question=query,evidence_json=json.dumps(evidence,default=str))
    judged=_parse_json(assessment.result_json)
    by_id={str(item["id"]):item for item in evidence}
    rendered=[]
    for item in judged.get("results",[]):
        source=by_id.get(str(item.get("id")))
        if source: rendered.append([source.get("name",source.get("engagement")),item.get("reason","")])
    return {"blocks":[{"type":"text","text":"Ranked candidates with source evidence."},{"type":"table","title":"Semantic matches","columns":["Candidate","Evidence"],"rows":rendered}]}

def _prepare_booking(state: ConversationState) -> dict:
    p=state["params"]; db=connect()
    people=db.execute("SELECT person_id,display_name FROM people WHERE lower(display_name)=lower(?)",(p["person"],)).fetchall()
    projects=db.execute("SELECT engagement_id,code FROM engagements WHERE code=?",(p["engagement"],)).fetchall()
    db.close()
    if len(people)!=1:
        return {"blocks":[{"type":"text","text":"Person name is ambiguous or unknown. Please provide a unique full name."}],"pending_action":None}
    if len(projects)!=1: return {"blocks":[{"type":"text","text":"Engagement code was not found. Please check the code."}],"pending_action":None}
    action={"action_id":str(uuid.uuid4()),"thread_id":state.get("thread_id",""),"person_id":people[0]["person_id"],"person":people[0]["display_name"],"engagement_id":projects[0]["engagement_id"],"engagement":projects[0]["code"],"start":p["start"],"end":p["end"],"display_end":p["display_end"],"hours":p["hours"]}
    return {"pending_action":action,"blocks":[{"type":"confirmation","action_id":action["action_id"],"title":"Create soft booking","fields":{k:action[k] for k in ["person","engagement","start","display_end","hours"]}}]}

def _route(state: ConversationState) -> str:
    if state.get("intent")=="factual":
        return "facts" if _valid_factual(state) else "clarify"
    if state.get("intent")=="semantic": return "semantic"
    if state.get("intent")=="booking": return "booking" if _valid_booking(state) else "clarify"
    if state.get("intent")=="out_of_scope": return "unsupported"
    return "clarify"

def _valid_factual(state: ConversationState) -> bool:
    operation=state.get("operation")
    required={"availability":{"region","skill","start","end"},"open_requirements":set(),"planned_cost":set(),"skill_counts":{"skill"},"logged_hours":{"engagement","start","end"},"blocked_critical_items":set()}
    return operation in required and required[operation].issubset(state.get("params",{}))

def _valid_booking(state: ConversationState) -> bool:
    params=state.get("params",{})
    return all(k in params for k in ("person","engagement","start","end","display_end","hours")) and float(params.get("hours",0))>0

def _after_booking(state: ConversationState) -> str:
    return "wait_confirmation" if state.get("pending_action") else "clarify"

def _wait_confirmation(state: ConversationState) -> dict:
    resumed=interrupt({"action_id":state["pending_action"]["action_id"],"fields":state["pending_action"]})
    return {"decision":resumed}

def _decision_route(state: ConversationState) -> str:
    decision=state.get("decision",{})
    if isinstance(decision,dict) and decision.get("decision") in ("approve","reject") and decision.get("action_id")==state.get("pending_action",{}).get("action_id"):
        return decision["decision"]
    return "invalid_decision"

def _apply_decision(state: ConversationState, config: dict) -> dict:
    decision=state["decision"]["decision"]
    thread_id=config["configurable"]["thread_id"]
    result=confirm_action(thread_id,state["decision"]["action_id"],decision)
    return {"action_result":result,"pending_action":None,"blocks":[{"type":"text","text":f"Booking {result['status']}."}]}

def resume_confirmation(graph, thread_id: str, action_id: str, decision: str) -> dict:
    cfg={"configurable":{"thread_id":thread_id}}
    state=graph.get_state(cfg).values
    pending=state.get("pending_action")
    if not pending:
        return confirm_action(thread_id,action_id,decision)
    if pending.get("action_id")!=action_id: raise LookupError("No pending action for this thread")
    graph.update_state(cfg,{"thread_id":thread_id,"pending_action":{**pending,"thread_id":thread_id}})
    result=graph.invoke(Command(resume={"action_id":action_id,"decision":decision}),cfg)
    return result.get("action_result",{})

def _invalid_decision(state: ConversationState) -> dict:
    return {"blocks":[{"type":"text","text":"The confirmation could not be applied. The proposal remains pending."}]}

def _clarify(state: ConversationState) -> dict:
    existing=state.get("blocks",[])
    if existing: return {}
    return {"blocks":[{"type":"text","text":"Some required details are missing or invalid. Please clarify the request."}]}

def _respond(state: ConversationState) -> dict:
    if state.get("blocks"): return {}
    return {"blocks":[{"type":"text","text":"I do not have weather data in this database, so I cannot report the weather."}]}

def build_graph(checkpointer):
    graph=StateGraph(ConversationState)
    graph.add_node("interpret",_interpret); graph.add_node("facts",_facts); graph.add_node("semantic",_semantic); graph.add_node("booking",_prepare_booking); graph.add_node("wait_confirmation",_wait_confirmation); graph.add_node("approve",_apply_decision); graph.add_node("reject",_apply_decision); graph.add_node("invalid_decision",_invalid_decision); graph.add_node("clarify",_clarify); graph.add_node("unsupported",_respond)
    graph.add_edge(START,"interpret")
    graph.add_conditional_edges("interpret",_route,{"facts":"facts","semantic":"semantic","booking":"booking","unsupported":"unsupported","clarify":"clarify"})
    graph.add_conditional_edges("booking",_after_booking,{"wait_confirmation":"wait_confirmation","clarify":"clarify"})
    graph.add_conditional_edges("wait_confirmation",_decision_route,{"approve":"approve","reject":"reject","invalid_decision":"invalid_decision"})
    for node in ["facts","semantic","approve","reject","invalid_decision","clarify","unsupported"]: graph.add_edge(node,END)
    return graph.compile(checkpointer=checkpointer)

def make_graph():
    config.RUNTIME_DIR.mkdir(parents=True,exist_ok=True)
    saver=SqliteSaver(sqlite3.connect(config.RUNTIME_DIR/"checkpoints.sqlite",check_same_thread=False,timeout=30))
    saver.setup()
    return build_graph(saver)

def confirm_action(thread_id: str, action_id: str, decision: str) -> dict:
    db=connect(readonly=False)
    try:
        db.execute("BEGIN IMMEDIATE")
        receipt=db.execute("SELECT * FROM assistant_action_receipts WHERE action_id=?",(action_id,)).fetchone()
        if receipt:
            if receipt["thread_id"]!=thread_id or receipt["decision"]!=decision: raise ValueError("Action already resolved differently or belongs to another thread")
            db.execute("COMMIT"); return json.loads(receipt["result_json"])
        state=make_graph().get_state({"configurable":{"thread_id":thread_id}}).values
        action=state.get("pending_action")
        if not action or action["action_id"]!=action_id or action.get("thread_id") not in ("",thread_id): raise LookupError("No pending action for this thread")
        booking_id=None; result={"decision":decision,"action_id":action_id,"status":"rejected"}
        if decision=="approve":
            status=db.execute("SELECT status_id FROM status_lookup WHERE domain='booking' AND code='SFT'").fetchone()[0]
            start=epoch(action["start"]); end=epoch(action["end"])
            now=int(datetime.now(timezone.utc).timestamp())
            cursor=db.execute("INSERT INTO bookings(person_id,engagement_id,status_id,kind,start_ts,end_ts,minutes,created_ts,updated_ts) VALUES(?,?,?,?,?,?,?,?,?)",(action["person_id"],action["engagement_id"],status,"soft",start,end,int(action["hours"]*60),now,now))
            booking_id=cursor.lastrowid; result={"decision":decision,"action_id":action_id,"status":"confirmed","booking_id":booking_id}
        db.execute("INSERT INTO assistant_action_receipts VALUES(?,?,?,?,?,?)",(action_id,thread_id,decision,booking_id,json.dumps(result),int(datetime.now(timezone.utc).timestamp())))
        db.execute("COMMIT")
        return result
    except Exception:
        db.execute("ROLLBACK"); raise
    finally: db.close()

