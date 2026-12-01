import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.queries import run_query

def test_open_requirements_gold_count():
    result=run_query("open_requirements",{})
    assert len(result["rows"])==32

def test_skill_counts_gold():
    result=run_query("skill_counts",{"skill":"DSPy / LLM Ops","min_proficiency":3})
    assert {r["region"]:r["people"] for r in result["rows"]}=={"AMER":1,"EMEA":1,"LATAM":3}

def test_cost_gold_total():
    result=run_query("planned_cost",{"business_unit":"Healthcare & Life Sciences"})
    assert abs(result["summary"]["total_usd"]-5157842.10)<1

def test_logged_hours_gold():
    result=run_query("logged_hours",{"engagement":"ENG-2026-0001","start":"2026-01-01","end":"2026-04-01"})
    assert abs(result["summary"]["total_hours"]-425)<.5
    assert result["rows"][0]["person"]=="Mark Stewart"

def test_blocked_critical_gold():
    result=run_query("blocked_critical_items",{})
    assert result["summary"]["total_blocked_critical_items"]==21

