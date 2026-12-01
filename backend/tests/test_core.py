import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.queries import run_query
from app.agent import _parse_json, _serialize_evidence_for_model, NormalizedRequest, _normalise_request, _heuristic, _valid_booking
from pydantic import ValidationError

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

def test_model_json_parser_accepts_fence_and_rejects_trailing_text():
    assert _parse_json('```json\n{"intent":"semantic"}\n```')=={"intent":"semantic"}
    try:
        _parse_json('{"intent":"semantic"} trailing text')
        assert False, "trailing text must be rejected"
    except ValueError:
        pass

def test_normalized_request_rejects_unimplemented_operation():
    try:
        NormalizedRequest.model_validate({"intent":"factual","operation":"drop_table","params":{}})
        assert False, "unimplemented operations must be rejected"
    except ValidationError:
        pass

def test_semantic_evidence_uses_lower_token_lossless_encoding():
    evidence={"candidates":[
        {"id":1,"name":"Ada","region":"EMEA","bio":"Data Engineer with 8 years of experience.","skills":"PostgreSQL:5; ETL Design:4"},
        {"id":2,"name":"Lin","region":"AMER","bio":"Data Engineer with 9 years of experience.","skills":"SQL Modeling:5"},
    ]}
    serialized,format_name,json_tokens,chosen_tokens=_serialize_evidence_for_model(evidence)
    import toon_format
    assert format_name=="toon"
    assert toon_format.loads(serialized)==evidence
    assert chosen_tokens<json_tokens

def test_nested_evidence_falls_back_when_toon_costs_more_tokens():
    evidence={"candidates":[
        {"id":1,"skills":[{"name":"PostgreSQL","level":5}]},
        {"id":2,"skills":[{"name":"ETL Design","level":4},{"name":"SQL","level":5}]},
    ]}
    serialized,format_name,json_tokens,chosen_tokens=_serialize_evidence_for_model(evidence)
    assert format_name=="json"
    assert serialized.startswith('{"candidates":')
    assert chosen_tokens==json_tokens

def test_booking_end_date_is_inclusive_and_converted_to_exclusive():
    parsed=_normalise_request({"intent":"booking","params":{"person":"Amanda Evans","engagement":"ENG-2026-0001","start":"2026-04-01T00:00:00Z","end":"2026-04-30","hours":40}})
    assert parsed["params"]["start"]=="2026-04-01"
    assert parsed["params"]["display_end"]=="2026-04-30"
    assert parsed["params"]["end"]=="2026-05-01"

def test_booking_requires_valid_interval_and_whole_minutes():
    base={"person":"Amanda Evans","engagement":"ENG-2026-0001","start":"2026-04-01","end":"2026-05-01","display_end":"2026-04-30","hours":40}
    assert _valid_booking({"params":base})
    assert not _valid_booking({"params":{**base,"hours":0.001}})
    assert not _valid_booking({"params":{**base,"end":"2026-04-01"}})

def test_booking_heuristic_respects_explicit_year():
    result=_heuristic("Soft-book Amanda Evans on ENG-2026-0001 for 40 hours in April 2027")
    assert result["params"]["start"]=="2027-04-01"
    assert result["params"]["display_end"]=="2027-04-30"
    assert result["params"]["end"]=="2027-05-01"

