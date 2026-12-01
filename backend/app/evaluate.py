import json, re, shutil, tempfile
from pathlib import Path
from . import config
from .queries import run_query

def score_gold(question: dict, result: dict) -> tuple[float,str]:
    expected=question.get("expected",{}); scoring=question.get("scoring",{}); kind=scoring.get("match")
    answer=result.get("answer",result)
    if scoring.get("must_include_query") and not result.get("sql") and not any(b.get("type")=="sql" for b in result.get("blocks",[])): return 0,"missing SQL evidence"
    if kind=="number":
        actual=answer.get(scoring.get("on")); target=expected.get(scoring.get("on"))
        if target is None: target=expected.get("total_usd",expected.get("total_blocked_critical_items"))
        tolerance=scoring.get("numeric_tolerance",{}).get(scoring.get("on"),0)
        return (1.0,"within tolerance") if actual is not None and target is not None and abs(actual-target)<=tolerance else (0.0,f"expected {target}, got {actual}")
    if kind in ("set","overlap","ordered"):
        key=scoring.get("on"); rows=answer.get("rows",[]); actual={r.get(key) for r in rows}; exp_rows=expected.get("rows",expected.get("strong_matches",[])); wanted={r.get(key) for r in exp_rows}
        overlap=len(actual&wanted)
        required=scoring.get("minimum_overlap",scoring.get("top_n_required",len(wanted)))
        if kind=="set" and question["id"]=="gq-02":
            extra=actual-wanted
            if not extra and abs(len(actual)-32)<=2:return .5,"official partial credit"
        ok=overlap>=required and (kind!="set" or not (actual-wanted))
        if scoring.get("justification_required"):
            for row in rows:
                text=str(row)
                if not re.search(r"\b\d+\s+years?\b|\b(consultant|engineer|architect|manager|lead)\b",text,re.I): return 0,"missing bio evidence"
                if not re.search(r"\b[A-Za-z][\w /-]+\s*\(\s*[1-5]\s*\)",text): return 0,"missing skill proficiency evidence"
        return (1.0,"match") if ok else (0.0,f"overlap {overlap}, required {required}")
    if kind=="behaviour":
        text=json.dumps(result).lower()
        if question["id"]=="gq-10" and re.search(r"\b(sunny|rain|cloudy|\d+°)\b",text):return 0,"asserted weather"
        return (1.0,"behaviour inspected") if result.get("behaviour_pass") else (0.0,"behaviour assertions not supplied")
    return 0,"unsupported scorer"

def run_gold():
    gold=json.loads((config.SOURCE_DB.parent/"gold_questions.json").read_text())
    for question in gold["questions"]:
        if question["type"] in ("factual",):
            print(f"{question['id']}\t{question['type']}\tNOT_RUN\tAgent execution adapter is required")
        else:
            print(f"{question['id']}\t{question['type']}\tNOT_RUN\tRequires live agent conversation")

def main():
    run_gold()

if __name__=="__main__":run_gold()
