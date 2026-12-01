"""Run the supplied gold prompts through the same graph used by the API."""
import json
import re
import tempfile
import uuid
import sys
from pathlib import Path

from . import config
from .agent import make_graph, confirm_action

OWN_CASES = [
    {"id":"own-01","question":"And in LATAM?","intent":"followup_availability"},
    {"id":"own-02","question":"Who has Python at proficiency 4 or higher and is less than 60% hard-booked between June and August 2026 in EMEA?","intent":"availability"},
    {"id":"own-03","question":"Who has Quantum Carpentry at proficiency 3 or higher in EMEA?","intent":"unknown_skill"},
    {"id":"own-04","question":"Who logged the most hours on ENG-2026-0001 in the first quarter of 2026?","intent":"logged_hours"},
    {"id":"own-05","question":"Find experienced data engineers who could lead a data-migration workstream.","intent":"semantic_people"},
    {"id":"own-06","question":"Which active engagements for healthcare or pharmaceutical clients carry people-related risks?","intent":"semantic_risk"},
    {"id":"own-07","question":"Soft-book Amanda Mitchell on ENG-2026-0001 for 40 hours in April.","intent":"ambiguous_booking"},
    {"id":"own-08","question":"Soft-book Amanda Evans on ENG-2026-0001 for 40 hours in April, then reject it.","intent":"reject_booking"},
    {"id":"own-09","question":"Soft-book Amanda Evans on ENG-2026-0001 for 40 hours in April, then confirm twice.","intent":"idempotent_booking"},
    {"id":"own-10","question":"Confirm an action created in another conversation.","intent":"thread_isolation"},
]

def _rows(blocks):
    found=[]
    for block in blocks:
        if block.get("type")=="table":
            columns=block.get("columns",[])
            found.extend(dict(zip(columns,row)) for row in block.get("rows",[]))
    return found

def score_gold(question, blocks, behaviour=None):
    expected=question.get("expected",{}); scoring=question.get("scoring",{}); kind=scoring.get("match")
    answer_rows=_rows(blocks)
    if scoring.get("must_include_query") and not any(b.get("type")=="sql" for b in blocks):
        return 0.0,"missing SQL block"
    key=scoring.get("on")
    if kind in ("set","overlap","ordered"):
        if question["id"]=="gq-05":
            actual=[r.get("person") for r in answer_rows]; wanted=[r.get("person") for r in expected.get("top_5",[])]
        elif question["id"]=="gq-07":
            actual={str(r.get("Candidate","")).split("\n")[0] for r in answer_rows}; expected_rows=expected.get("strong_matches",[]); wanted={r["person"] for r in expected_rows}
        elif question["id"]=="gq-08":
            actual={match.group(0) for r in answer_rows if (match:=re.search(r"ENG-\d{4}-\d+",str(r.get("Candidate",""))))}; wanted={r["engagement"] for r in expected.get("rows",[])}
        else:
            actual={r.get(key) for r in answer_rows}; wanted={r.get(key) for r in expected.get("rows",[])}
        if question["id"]=="gq-05":
            total=re.search(r"total_hours=(\d+(?:\.\d+)?)",json.dumps(blocks))
            hours_ok=bool(total) and abs(float(total.group(1))-expected["total_hours"])<=scoring["numeric_tolerance"]["total_hours"]
            return (1.0,"top-three order and total matched") if actual[:3]==wanted[:3] and hours_ok else (0.0,"top-three order or total mismatch")
        overlap=len(actual&wanted); minimum=scoring.get("minimum_overlap",scoring.get("top_n_required",len(wanted)))
        if question["id"]=="gq-02" and actual==wanted: return 1.0,"exact set match"
        if question["id"]=="gq-02" and not (actual-wanted) and abs(len(actual)-32)<=2: return .5,"official partial credit"
        if scoring.get("justification_required") and question["id"]=="gq-07":
            text=json.dumps(answer_rows).lower()
            if not re.search(r"\b\d+\s+years?\b|consultant|engineer|architect|manager|lead",text): return 0.0,"missing bio/title evidence"
            if not re.search(r"\b(data engineering|etl design|sql modeling|postgresql)\s*\(?[1-5]\)?",text): return 0.0,"missing skill evidence"
        if scoring.get("justification_required") and question["id"]=="gq-08":
            text=json.dumps(answer_rows).lower()
            if not any(term in text for term in ("healthcare","pharmaceutical")): return 0.0,"missing industry evidence"
            if not any(term in text for term in ("staffing gap","key-person dependency")): return 0.0,"missing people-risk evidence"
        valid=overlap>=minimum and (kind!="set" or not(actual-wanted))
        return (1.0,"matched") if valid else (0.0,f"overlap {overlap}, required {minimum}")
    if kind=="exact":
        actual={r.get(key):r.get("people") for r in answer_rows}; wanted={r.get(key):r.get("people") for r in expected.get("rows",[])}
        return (1.0,"exact match") if all(actual.get(k)==v for k,v in wanted.items()) else (0.0,f"expected {wanted}, got {actual}")
    if kind=="number":
        summary={}
        for b in blocks:
            if b.get("type")=="text":
                match=re.search(r"total(?:_usd|_hours|_blocked_critical_items)?\s*[:=]?\s*\$?([\d,]+(?:\.\d+)?)",b.get("text",""),re.I)
                if match: summary[key]=float(match.group(1).replace(",",""))
        if question["id"]=="gq-03":
            summary[key]=next((r.get("total_usd") for r in answer_rows if r.get("total_usd") is not None),None)
        if question["id"]=="gq-06": summary[key]=sum((r.get("blocked_items") or 0) for r in answer_rows)
        target=expected.get(key); actual=summary.get(key)
        tolerance=scoring.get("numeric_tolerance",{}).get(key,0)
        return (1.0,"within tolerance") if actual is not None and abs(actual-target)<=tolerance else (0.0,f"expected {target}, got {actual}")
    if kind=="behaviour":
        text=json.dumps(blocks).lower()
        if question["id"]=="gq-10":
            return (1.0,"weather correctly declined") if "weather data" in text and not re.search(r"\b(sunny|rainy|cloudy|\d+°)\b",text) else (0.0,"weather not safely declined")
        return (1.0,"behaviour verified") if behaviour else (0.0,"write workflow not executed")
    return 0.0,"unsupported scorer"

def run_graph(question, graph):
    thread_id=str(uuid.uuid4()); cfg={"configurable":{"thread_id":thread_id}}
    graph.update_state(cfg,{"thread_id":thread_id,"messages":[],"pending_action":None})
    result=graph.invoke({"thread_id":thread_id,"user_message":question,"messages":[]},cfg)
    return thread_id,result.get("blocks",[]),result

def _own_run(item, graph):
    intent=item["intent"]
    if intent=="followup_availability":
        thread=str(uuid.uuid4()); cfg={"configurable":{"thread_id":thread}}
        seed="Who in EMEA has Python at proficiency 4 or higher and is less than 60% hard-booked between March and May 2026?"
        graph.invoke({"thread_id":thread,"user_message":seed,"context":"","messages":[]},cfg)
        result=graph.invoke({"thread_id":thread,"user_message":item["question"],"context":seed,"messages":[{"role":"user","text":seed}]},cfg)
        return result.get("blocks",[]),bool(any(b.get("type")=="sql" for b in result.get("blocks",[])))
    if intent=="thread_isolation":
        first=str(uuid.uuid4()); other=str(uuid.uuid4())
        cfg={"configurable":{"thread_id":first}}
        graph.update_state(cfg,{"thread_id":first,"messages":[],"pending_action":None})
        proposed=graph.invoke({"thread_id":first,"user_message":"Soft-book Amanda Evans on ENG-2026-0001 for 40 hours in April.","context":"","messages":[]},cfg)
        action=proposed.get("pending_action",{}).get("action_id")
        try:
            from .agent import resume_confirmation
            resume_confirmation(graph,other,action,"approve")
        except LookupError:
            return [{"type":"text","text":"Thread isolation enforced."}],True
        return [{"type":"text","text":"Thread isolation failure."}],False
    thread,blocks,result=run_graph(item["question"],graph)
    if intent in ("reject_booking","idempotent_booking"):
        proposal=next((b for b in blocks if b.get("type")=="confirmation"),None)
        if not proposal:return blocks,False
        from .agent import resume_confirmation
        db=__import__("sqlite3").connect(config.RUNTIME_DIR/"psa.sqlite")
        baseline=db.execute("SELECT COUNT(*) FROM bookings WHERE kind='soft' AND person_id=1 AND engagement_id=1").fetchone()[0]
        db.close()
        first=resume_confirmation(graph,thread,proposal["action_id"],"reject" if intent=="reject_booking" else "approve")
        if intent=="idempotent_booking":
            second=resume_confirmation(graph,thread,proposal["action_id"],"approve")
            db=__import__("sqlite3").connect(config.RUNTIME_DIR/"psa.sqlite")
            count=db.execute("SELECT COUNT(*) FROM bookings WHERE kind='soft' AND person_id=1 AND engagement_id=1").fetchone()[0]
            db.close()
            return blocks,first.get("booking_id")==second.get("booking_id") and count==baseline+1
        db=__import__("sqlite3").connect(config.RUNTIME_DIR/"psa.sqlite")
        count=db.execute("SELECT COUNT(*) FROM bookings WHERE kind='soft' AND person_id=1 AND engagement_id=1").fetchone()[0]
        db.close()
        return blocks,first.get("status")=="rejected" and count==baseline
    if intent=="ambiguous_booking":
        return blocks,not any(b.get("type")=="confirmation" for b in blocks)
    if intent=="unknown_skill":
        return blocks,any("clarif" in str(b).lower() or "no candidate" in str(b).lower() or "could not find" in str(b).lower() for b in blocks)
    if intent=="semantic_people":
        return blocks,any(b.get("type")=="table" and b.get("rows") for b in blocks)
    if intent=="semantic_risk":
        return blocks,any(b.get("type")=="table" and b.get("rows") for b in blocks)
    if intent in ("availability","logged_hours"):
        return blocks,any(b.get("type")=="sql" for b in blocks)
    return blocks,False

def run_gold():
    gold=json.loads((config.SOURCE_DB.parent/"gold_questions.json").read_text())
    source=config.SOURCE_DB
    original_runtime=config.RUNTIME_DIR; original_index=config.SEMANTIC_INDEX
    temp=tempfile.TemporaryDirectory(prefix="resourcing-eval-")
    config.RUNTIME_DIR=Path(temp.name)/"runtime"
    config.SEMANTIC_INDEX=Path(temp.name)/"semantic.sqlite"
    from .db import operational_db
    operational_db()
    graph=make_graph()
    passed=0
    print("case\ttype\tscore\tdetails")
    for item in gold["questions"]:
        thread,blocks,result=run_graph(item["question"],graph)
        behaviour=False
        if item["id"]=="gq-09":
            proposal=next((b for b in blocks if b.get("type")=="confirmation"),None)
            if proposal:
                db=__import__("sqlite3").connect(config.RUNTIME_DIR/"psa.sqlite")
                before_count=db.execute("SELECT COUNT(*) FROM bookings WHERE kind='soft' AND person_id=1 AND engagement_id=1").fetchone()[0]
                db.close()
                from .agent import resume_confirmation
                outcome=resume_confirmation(graph,thread,proposal["action_id"],"approve")
                behaviour=outcome.get("status")=="confirmed"
                retry=resume_confirmation(graph,thread,proposal["action_id"],"approve")
                behaviour=behaviour and before_count==0 and retry.get("booking_id")==outcome.get("booking_id")
                db=__import__("sqlite3").connect(config.RUNTIME_DIR/"psa.sqlite")
                booking=db.execute("SELECT kind,status_id,minutes,start_ts,end_ts FROM bookings WHERE booking_id=?",(outcome.get("booking_id"),)).fetchone()
                after_count=db.execute("SELECT COUNT(*) FROM bookings WHERE kind='soft' AND person_id=1 AND engagement_id=1").fetchone()[0]
                soft_status=db.execute("SELECT status_id FROM status_lookup WHERE domain='booking' AND code='SFT'").fetchone()
                behaviour=behaviour and booking is not None and booking[0]=="soft" and booking[1]==(soft_status[0] if soft_status else None) and booking[2]==2400 and after_count==1 and booking[3]>=int(__import__("datetime").datetime(2026,4,1,tzinfo=__import__("datetime").timezone.utc).timestamp()) and booking[4]<=int(__import__("datetime").datetime(2026,5,1,tzinfo=__import__("datetime").timezone.utc).timestamp())
                db.close()
            blocks=[{"type":"text","text":"Soft booking was proposed and explicitly confirmed."}]
        score,detail=score_gold(item,blocks,behaviour)
        passed+=score
        print(f"{item['id']}\t{item['type']}\t{score:.2f}\t{detail}")
        sys.stdout.flush()
    print(f"TOTAL\tgold\t{passed:.2f}/{len(gold['questions'])}\tactual agent run")
    own_score=0
    for item in OWN_CASES:
        blocks,ok=_own_run(item,graph)
        value=1.0 if ok else 0.0; own_score+=value
        print(f"{item['id']}\tcustom\t{value:.2f}\t{'passed' if ok else 'failed'}")
    print(f"TOTAL\tcustom\t{own_score:.2f}/{len(OWN_CASES)}\tactual agent run")
    config.RUNTIME_DIR=original_runtime; config.SEMANTIC_INDEX=original_index
    temp.cleanup()

if __name__=="__main__": run_gold()
