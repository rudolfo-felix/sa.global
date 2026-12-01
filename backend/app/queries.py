from datetime import date, datetime, timezone
from typing import Any
from .db import connect, dict_rows

def epoch(day: str) -> int:
    normalized=day[:10]
    return int(datetime.combine(date.fromisoformat(normalized), datetime.min.time(), tzinfo=timezone.utc).timestamp())

def run_query(operation: str, params: dict[str, Any]) -> dict:
    db = connect()
    try:
        if operation == "availability":
            sql = """WITH cand AS (
 SELECT p.person_id,p.display_name,ps.proficiency FROM people p
 JOIN person_skills ps ON ps.person_id=p.person_id JOIN skills s ON s.skill_id=ps.skill_id
 WHERE p.location_region=:region AND s.name=:skill AND ps.proficiency>=:min_proficiency),
 hard AS (SELECT person_id,SUM(minutes)/60.0 hours FROM bookings WHERE kind='hard'
 AND start_ts<:end_ts AND end_ts>=:start_ts GROUP BY person_id)
 SELECT c.person_id,c.display_name person,c.proficiency,ROUND(COALESCE(h.hours,0),1) hard_booked_hours,
 ROUND(COALESCE(h.hours,0)/:capacity_hours*100,1) hard_booked_pct FROM cand c
 LEFT JOIN hard h ON h.person_id=c.person_id WHERE COALESCE(h.hours,0)/:capacity_hours*100<:max_pct
 ORDER BY hard_booked_hours,c.display_name"""
            bound = {"region":params["region"],"skill":params["skill"],"min_proficiency":params.get("min_proficiency",4),"start_ts":epoch(params["start"]),"end_ts":epoch(params["end"]),"capacity_hours":params.get("capacity_hours",520),"max_pct":params.get("max_pct",60)}
        elif operation == "open_requirements":
            sql = """SELECT rr.requirement_id,rr.name,en.code engagement FROM resource_requirements rr
 JOIN status_lookup sl ON sl.status_id=rr.status_id AND sl.domain='requirement' AND sl.state_group='open'
 JOIN engagements en ON en.engagement_id=rr.engagement_id
 WHERE EXISTS(SELECT 1 FROM risks k WHERE k.engagement_id=en.engagement_id AND k.severity='critical')
 AND NOT EXISTS(SELECT 1 FROM requirement_requests rq WHERE rq.requirement_id=rr.requirement_id AND rq.state='submitted')
 ORDER BY rr.requirement_id"""
            bound = {}
        elif operation == "planned_cost":
            sql = """SELECT SUM(en.planned_cost_cents/100.0*fx.fx_rate) total_usd FROM engagements en
 JOIN status_lookup sl ON sl.status_id=en.status_id AND sl.domain='project' AND sl.code='ACT'
 JOIN business_units bu ON bu.business_unit_id=en.business_unit_id AND bu.name LIKE :business_unit
 JOIN (SELECT currency_id,MAX(fx_rate) fx_rate FROM rate_cards GROUP BY currency_id) fx ON fx.currency_id=en.currency_id"""
            bound = {"business_unit":f"%{params.get('business_unit','Healthcare & Life Sciences')}%"}
        elif operation == "skill_counts":
            sql = """SELECT p.location_region region,COUNT(DISTINCT p.person_id) people FROM people p
 JOIN person_skills ps ON ps.person_id=p.person_id JOIN skills s ON s.skill_id=ps.skill_id
 WHERE s.name=:skill AND ps.proficiency>=:min_proficiency GROUP BY p.location_region ORDER BY region"""
            bound = {"skill":params["skill"],"min_proficiency":params.get("min_proficiency",3)}
        elif operation == "logged_hours":
            sql = """SELECT p.display_name person,SUM(te.minutes)/60.0 hours FROM time_entries te
 JOIN work_items wi ON wi.work_item_id=te.work_item_id JOIN engagements en ON en.engagement_id=wi.engagement_id
 JOIN people p ON p.person_id=te.person_id WHERE en.code=:engagement AND te.entry_ts>=:start_ts AND te.entry_ts<:end_ts
 GROUP BY p.person_id ORDER BY hours DESC,p.display_name LIMIT :limit"""
            bound = {"engagement":params["engagement"],"start_ts":epoch(params["start"]),"end_ts":epoch(params["end"]),"limit":params.get("limit",5)}
        elif operation == "blocked_critical_items":
            sql = """SELECT en.code engagement,COUNT(*) blocked_items FROM work_items wi
 JOIN status_lookup ts ON ts.status_id=wi.status_id AND ts.domain='task' AND ts.code='BLK'
 JOIN engagements en ON en.engagement_id=wi.engagement_id
 JOIN status_lookup es ON es.status_id=en.status_id AND es.domain='project' AND es.code='ACT'
 WHERE wi.is_critical=1 GROUP BY en.engagement_id ORDER BY blocked_items DESC,en.code"""
            bound = {}
        else:
            raise ValueError(f"Unsupported factual operation: {operation}")
        rows = dict_rows(db.execute(sql, bound))
        summary = {}
        if operation == "planned_cost": summary = {"total_usd": round(rows[0]["total_usd"] or 0,2)}
        if operation == "logged_hours":
            total = db.execute("""SELECT SUM(te.minutes)/60.0 FROM time_entries te JOIN work_items wi USING(work_item_id) JOIN engagements en USING(engagement_id) WHERE en.code=? AND te.entry_ts>=? AND te.entry_ts<?""",(bound["engagement"],bound["start_ts"],bound["end_ts"])).fetchone()[0]
            summary = {"total_hours":round(total or 0,1)}
        if operation == "blocked_critical_items": summary={"total_blocked_critical_items":sum(r["blocked_items"] for r in rows),"top_engagements":[r for r in rows if rows and r["blocked_items"]==rows[0]["blocked_items"]]}
        return {"rows":rows,"summary":summary,"sql":sql,"parameters":bound}
    finally:
        db.close()

