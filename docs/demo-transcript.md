# Demo transcript

Captured from the running API on 2026-12-01. The booking conversation uses two separate Uvicorn processes with the same SQLite checkpoint file.

## Structured availability

> User: Who in EMEA has Python at proficiency 4 or higher and is less than 60% hard-booked between March and May 2026?

Assistant: Query returned 6 row(s).

Returned 6 consultants. The first three are Edward Hill, Matthew Hill, Matthew White.

```sql
WITH cand AS (
 SELECT p.person_id,p.display_name,ps.proficiency FROM people p
 JOIN person_skills ps ON ps.person_id=p.person_id JOIN skills s ON s.skill_id=ps.skill_id
 WHERE p.location_region=:region AND s.name=:skill AND ps.proficiency>=:min_proficiency),
 hard AS (SELECT person_id,SUM(minutes)/60.0 hours FROM bookings WHERE kind='hard'
 AND start_ts<:end_ts AND end_ts>=:start_ts GROUP BY person_id)
 SELECT c.person_id,c.display_name person,c.proficiency,ROUND(COALESCE(h.hours,0),1) hard_booked_hours,
 ROUND(COALESCE(h.hours,0)/:capacity_hours*100,1) hard_booked_pct FROM cand c
 LEFT JOIN hard h ON h.person_id=c.person_id WHERE COALESCE(h.hours,0)/:capacity_hours*100<:max_pct
 ORDER BY hard_booked_hours,c.display_name
```

Parameters: `{"capacity_hours": 520, "end_ts": 1780272000, "max_pct": 60, "min_proficiency": 4, "region": "EMEA", "skill": "Python", "start_ts": 1772323200}`

## Semantic recommendation

> User: Find experienced data engineers who could lead a data-migration workstream.

Assistant: Ranked candidates with source evidence.

- **Matthew Evans**. Matthew Evans is a EMEA-based Data Engineer with 8 years of experience delivering enterprise software and consulting engagements. Skills: PostgreSQL (5)

- **Emily Allen**. Emily Allen is a LATAM-based Data Engineer with 8 years of experience delivering enterprise software and consulting engagements. Skills: SQL Modeling (5)

- **David Brown**. David Brown is a APAC-based Data Engineer with 7 years of experience delivering enterprise software and consulting engagements. Skills: SQL Modeling (5)

## Confirm booking after API restart

> User: Soft-book Amanda Evans on ENG-2026-0001 for 40 hours in April.

Assistant proposed: `Amanda Evans`, `ENG-2026-0001`, `2026-04-01` through `2026-04-30`, `40` hours.

Pending proposal persisted before restart: `true`.

API restarted in a new process. Proposal restored from checkpointer: `true`.

Assistant: Booking `confirmed` with `booking_id=2621`. Repeating confirmation returned the same ID: `true`.
