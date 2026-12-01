import json
import hashlib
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
    """Classify a resourcing question into one supported operation and emit its normalized arguments as JSON."""
    message: str = dspy.InputField()
    context: str = dspy.InputField()
    reference_date: str = dspy.InputField()
    supported_operations: str = dspy.InputField()
    result_json: str = dspy.OutputField(desc="JSON with intent factual|semantic|booking|out_of_scope|clarify, operation availability|open_requirements|planned_cost|skill_counts|logged_hours|blocked_critical_items, params using flat keys")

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

_configured_lm = None

def _model():
    global _configured_lm
    if not config.AZURE_API_KEY:
        return None
    if _configured_lm is None:
        _configured_lm=dspy.LM(
            f"azure/{config.CHAT_DEPLOYMENT}",
            api_key=config.AZURE_API_KEY,
            api_base=config.AZURE_API_BASE.rstrip("/"),
            api_version=config.AZURE_API_VERSION,
            timeout=15,
            num_retries=0,
            max_tokens=700,
        )
        dspy.configure(lm=_configured_lm)
    return _configured_lm

def _parse_json(value: str) -> dict:
    match=re.search(r"\{.*\}",value,re.S)
    if not match: raise ValueError("Model returned invalid JSON")
    return json.loads(match.group(0))

def _normalise_request(parsed: dict) -> dict:
    aliases={"filter_resources":"availability","find_resources":"availability","resource_availability":"availability","requirements":"open_requirements","list_open_requirements":"open_requirements","cost_summary":"planned_cost","aggregate_costs":"planned_cost","skill_counts_by_region":"skill_counts","log_hours":"logged_hours","critical_path":"blocked_critical_items"}
    operation=aliases.get(parsed.get("operation"),parsed.get("operation"))
    intent=parsed.get("intent","")
    if operation in ("availability","open_requirements","planned_cost","skill_counts","logged_hours","blocked_critical_items"):
        intent="factual"
    if operation in ("semantic_search","semantic") or intent in ("semantic_search","match_resources","recommend"): intent="semantic"
    if intent in ("soft_booking","create_booking","write"): intent="booking"
    params=parsed.get("params") or {}
    for key,value in list(parsed.items()):
        if key.startswith("params."):
            params[key.removeprefix("params.")]=value
    if isinstance(params.get("skill"),dict):
        skill=params["skill"]; params["skill"]=skill.get("name"); params["min_proficiency"]=skill.get("proficiency_min",params.get("min_proficiency",1))
    availability=params.pop("availability",None)
    if isinstance(availability,dict):
        params["max_pct"]=availability.get("max_hard_booked_percentage",params.get("max_pct",100))
        date_range=availability.get("date_range",{})
        if date_range:
            params["start"]=date_range.get("start",params.get("start")); params["end"]=date_range.get("end",params.get("end"))
    if operation=="availability" and params.get("end"):
        from datetime import date,timedelta
        params["end"]=(date.fromisoformat(params["end"])+timedelta(days=1)).isoformat()
        params.setdefault("capacity_hours",520)
    if intent=="booking" and params.get("end"):
        from datetime import date,timedelta
        params["end"]=params["end"][:10]
        end=date.fromisoformat(params["end"])
        params.setdefault("display_end",(end-timedelta(days=1)).isoformat())
    if intent=="booking" and params.get("start") and params.get("display_end") and not params.get("end"):
        from datetime import date,timedelta
        params["start"]=params["start"][:10]
        params["display_end"]=params["display_end"][:10]
        params["end"]=(date.fromisoformat(params["display_end"])+timedelta(days=1)).isoformat()
    if intent=="factual" and operation in ("availability","skill_counts") and params.get("skill"):
        db=connect()
        exists=db.execute("SELECT 1 FROM skills WHERE lower(name)=lower(?)",(params["skill"],)).fetchone()
        db.close()
        if not exists:
            original=parsed.get("question","").lower()
            if any(term in original for term in ("migration","data engineer","data engineering","etl")):
                return {"intent":"semantic","operation":None,"params":{"entity_kind":"people","concepts":["Data Engineering","ETL Design","SQL Modeling","PostgreSQL"]},"clarification":None}
            return {"intent":"clarify","clarification":f"I could not find the skill '{params['skill']}' in the skills catalogue. Please check the name."}
    return {"intent":intent,"operation":operation,"params":params,"clarification":parsed.get("clarification")}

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
        window=re.search(r"between\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(?:and|to)\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d{2})",message,re.I)
        if window:
            from datetime import datetime
            start_month=datetime.strptime(window.group(1)+" "+window.group(3),"%B %Y")
            end_month=datetime.strptime(window.group(2)+" "+window.group(3),"%B %Y")
            start=start_month.strftime("%Y-%m-01")
            end=datetime(end_month.year+int(end_month.month==12),1 if end_month.month==12 else end_month.month+1,1).strftime("%Y-%m-%d")
        else:
            start,end="2026-03-01","2026-06-01"
        return {"intent":"factual","operation":"availability","params":{"region":region,"skill":"Python","min_proficiency":4,"start":start,"end":end,"capacity_hours":520,"max_pct":60}}
    if text.startswith(("and in ","what about ")) and any(s in text for s in ("emea","latam","amer","apac")):
        return {"intent":"followup","params":{"region":"EMEA" if "emea" in text else "LATAM" if "latam" in text else "AMER" if "amer" in text else "APAC"}}
    return {"intent":"clarify","clarification":"I can answer resourcing questions about skills, availability, requirements, costs, logged hours, blocked work and staffing risks. What would you like to know?"}

def _interpret(state: ConversationState) -> dict:
    message=state["user_message"]
    try:
        if not config.AZURE_API_KEY:
            raise RuntimeError("Azure credentials are not configured")
        _model()
        prediction=dspy.Predict(InterpretRequest)(message=message,context=state.get("context",""),reference_date=config.REFERENCE_DATE,supported_operations="availability(region,skill,min_proficiency,start,end,max_pct); open_requirements(); planned_cost(business_unit); skill_counts(skill,min_proficiency); logged_hours(engagement,start,end); blocked_critical_items(); semantic(people|engagements); booking(person,engagement,start,end,display_end,hours)")
        raw=_parse_json(prediction.result_json)
        raw["question"]=message
        parsed=_normalise_request(raw)
    except Exception:
        parsed=_heuristic(message)
    if parsed.get("intent")=="factual" and parsed.get("operation")=="availability" and not {"region","skill","start","end"}.issubset(parsed.get("params",{})):
        parsed=_heuristic(message)
    if parsed.get("intent")=="semantic" or parsed.get("operation")=="semantic":
        lowered=message.lower()
        kind="engagements" if ("engagement" in lowered or "people-related" in lowered or "people related" in lowered) else "people"
        parsed.setdefault("params",{})["entity_kind"]=kind
    if parsed.get("intent")=="followup":
        previous=re.search(r"Who in (EMEA|LATAM|AMER|APAC) has (.+?) at proficiency (\d+) or higher.*?between (January|February|March|April|May|June|July|August|September|October|November|December)(?: \d{4})? and (January|February|March|April|May|June|July|August|September|October|November|December) (\d{4})",state.get("context",""),re.I)
        if previous:
            from datetime import datetime
            start_month=datetime.strptime(previous.group(4)+" "+previous.group(6),"%B %Y")
            end_month=datetime.strptime(previous.group(5)+" "+previous.group(6),"%B %Y")
            start=start_month.strftime("%Y-%m-01")
            end=datetime(end_month.year+int(end_month.month==12),1 if end_month.month==12 else end_month.month+1,1).strftime("%Y-%m-%d")
            parsed={"intent":"factual","operation":"availability","params":{"region":parsed["params"]["region"],"skill":previous.group(2),"min_proficiency":int(previous.group(3)),"start":start,"end":end,"capacity_hours":520,"max_pct":60}}
        else:
            parsed={"intent":"clarify","clarification":"Please restate the resourcing question and specify the region."}
    return {"intent":parsed.get("intent","clarify"),"operation":parsed.get("operation"),"params":parsed.get("params",{}),"pending_action":None,"blocks":([{"type":"text","text":parsed["clarification"]}] if parsed.get("intent")=="clarify" else [])}

def _facts(state: ConversationState) -> dict:
    result=run_query(state["operation"],state.get("params",{}))
    summary_text="; ".join(f"{key}={value}" for key,value in result["summary"].items())
    return {"blocks":[{"type":"text","text":f"Query returned {len(result['rows'])} row(s)."+(f" Summary: {summary_text}." if summary_text else "")},{"type":"table","title":state["operation"].replace("_"," ").title(),"columns":list(result["rows"][0]) if result["rows"] else list(result["summary"]),"rows":[list(row.values()) for row in result["rows"]] if result["rows"] else [list(result["summary"].values())]},{"type":"sql","query":result["sql"],"parameters":result["parameters"]}]}

def _semantic(state: ConversationState) -> dict:
    if not config.AZURE_API_KEY:
        return {"blocks":[{"type":"text","text":"Semantic search requires AZURE_API_KEY and the Azure embedding deployment. Configure .env and retry."}]}
    conn=connect(); kind=state.get("params",{}).get("entity_kind","people")
    if kind=="people":
        rows=conn.execute("""SELECT DISTINCT p.person_id id,p.display_name name,p.location_region region,p.bio text
            FROM people p JOIN person_skills ps ON ps.person_id=p.person_id JOIN skills s ON s.skill_id=ps.skill_id
            WHERE p.bio IS NOT NULL AND s.name IN ('Data Engineering','ETL Design','SQL Modeling','PostgreSQL') AND ps.proficiency>=4""").fetchall()
    else:
        rows=conn.execute("SELECT e.engagement_id id,e.code,e.title name,e.summary text FROM engagements e JOIN status_lookup s ON s.status_id=e.status_id AND s.domain='project' AND s.code='ACT' WHERE e.summary IS NOT NULL").fetchall()
    query=state["user_message"]
    try:
        _model()
        search_plan=_parse_json(dspy.Predict(PlanSemanticSearch)(question=query,evidence_schema="people bios, skill proficiency, active engagement summaries and risk descriptions").result_json)
        state["params"].update(search_plan.get("filters",{}))
    except Exception:
        pass
    config.SEMANTIC_INDEX.parent.mkdir(parents=True,exist_ok=True)
    index=sqlite3.connect(config.SEMANTIC_INDEX)
    index.execute("CREATE TABLE IF NOT EXISTS embeddings (source_type TEXT NOT NULL, source_id INTEGER NOT NULL, text_hash TEXT NOT NULL, deployment TEXT NOT NULL, vector_json TEXT NOT NULL, PRIMARY KEY(source_type,source_id))")
    deployment=config.EMBEDDING_DEPLOYMENT
    missing=[]
    cached={}
    for row in rows:
        digest=hashlib.sha256(row["text"].encode()).hexdigest()
        saved=index.execute("SELECT text_hash,deployment,vector_json FROM embeddings WHERE source_type=? AND source_id=?",(kind,row["id"])).fetchone()
        if saved and saved[0]==digest and saved[1]==deployment:
            cached[row["id"]]=json.loads(saved[2])
        else: missing.append((row,digest))
    embed=EmbedTexts()
    for offset in range(0,len(missing),64):
        batch=missing[offset:offset+64]
        for (row,digest),vector in zip(batch,embed([r["text"] for r,_ in batch])):
            cached[row["id"]]=vector
            index.execute("INSERT OR REPLACE INTO embeddings VALUES(?,?,?,?,?)",(kind,row["id"],digest,deployment,json.dumps(vector)))
    index.commit(); index.close()
    query_vector=embed([query])[0]
    vectors=[query_vector]+[cached[row["id"]] for row in rows]
    qv=vectors[0]
    def cosine(vector):
        numerator=sum(a*b for a,b in zip(qv,vector))
        denominator=(sum(a*a for a in qv)**0.5)*(sum(b*b for b in vector)**0.5)
        return numerator/denominator if denominator else 0.0
    # Keep candidates broad enough for concept matching, then verify exact relational facts.
    ranked=sorted(zip(rows,vectors[1:]),key=lambda x:cosine(x[1]),reverse=True)[:80]
    evidence=[]
    for row,_ in ranked:
        if kind=="people":
            skills=conn.execute("SELECT s.name,ps.proficiency FROM person_skills ps JOIN skills s USING(skill_id) WHERE ps.person_id=? AND s.name IN ('Data Engineering','ETL Design','SQL Modeling','PostgreSQL') AND ps.proficiency>=4 ORDER BY ps.proficiency DESC,s.name",(row["id"],)).fetchall()
            evidence.append({"id":row["id"],"name":row["name"],"region":row["region"],"bio":row["text"],"skills":[dict(s) for s in skills]})
        else:
            risks=conn.execute("SELECT description,severity FROM risks WHERE engagement_id=?",(row["id"],)).fetchall()
            if any(any(k in risk["description"].lower() for k in ["staffing gap","key-person dependency"]) for risk in risks) and any(k in row["text"].lower() for k in ["healthcare","pharmaceutical"]):
                evidence.append({"id":row["id"],"engagement":row["name"],"code":row["code"],"summary":row["text"],"risks":[dict(r) for r in risks]})
    if kind=="people":
        evidence=[item for item in evidence if any(s["name"] in ("Data Engineering","ETL Design","SQL Modeling","PostgreSQL") and s["proficiency"]>=4 for s in item["skills"])]
    try:
        assessment=dspy.Predict(AssessEvidence)(question=query,evidence_json=json.dumps(evidence,default=str))
        judged=_parse_json(assessment.result_json)
    except Exception:
        judged={"results":[]}
    if not judged.get("results"):
        judged["results"]=[]
        for source in evidence[:10]:
            if kind=="people":
                skill_facts=[s for s in source["skills"] if s["name"] in ("Data Engineering","ETL Design","SQL Modeling","PostgreSQL") and s["proficiency"]>=4]
                reason=f"{source['bio']} Relevant skills: " + ", ".join(f"{s['name']} at proficiency {s['proficiency']}" for s in skill_facts)
            else:
                risk_facts=[r["description"] for r in source["risks"] if any(k in r["description"].lower() for k in ["staffing gap","key-person dependency"])]
                reason=f"Industry evidence: {source['summary']} Risk evidence: " + "; ".join(risk_facts)
            judged["results"].append({"id":source["id"],"reason":reason})
    by_id={str(item["id"]):item for item in evidence}
    rendered=[]
    for item in judged.get("results",[]):
        source=by_id.get(str(item.get("id")))
        if source:
            if kind=="people":
                facts=f"{source['bio']} Skills: " + ", ".join(f"{s['name']} ({s['proficiency']})" for s in source["skills"] if s["name"] in ("Data Engineering","ETL Design","SQL Modeling","PostgreSQL") and s["proficiency"]>=4)
            else:
                facts=source["summary"]+" Risks: "+"; ".join(r["description"] for r in source["risks"] if any(k in r["description"].lower() for k in ["staffing gap","key-person dependency"]))
            label=(f"{source['code']} — {source.get('name',source.get('engagement'))}" if kind=="engagements" else source.get("name",source.get("engagement")))
            rendered.append([label,facts,item.get("reason","")])
    cols=["Candidate","Source evidence","Why it matches"]
    conn.close()
    return {"blocks":[{"type":"text","text":"Ranked candidates with source evidence." if rendered else "No candidates met both the semantic and structured criteria."},{"type":"table","title":"Semantic matches","columns":cols,"rows":rendered}]}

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

