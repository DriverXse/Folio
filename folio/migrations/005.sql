-- The old work log recorded duration, never billing authorization.
INSERT INTO time_records(engagement,user,day,kind,label,minutes,cents,billable,work_entry)
SELECT r.engagement,r.actor,substr(json_extract(r.payload,'$.occurred'),1,10),'Work',
       coalesce(json_extract(r.payload,'$.summary'),'Historical activity'),0,0,0,r.id
FROM entries r WHERE r.kind='Work log' AND NOT EXISTS(SELECT 1 FROM time_records t WHERE t.work_entry=r.id);
-- v2 time entries had a separate identity. Preserve that identity and its statement.
CREATE TEMP TABLE legacy_map AS SELECT t.id AS tid,(SELECT coalesce(max(id),0) FROM entries)+row_number() OVER (ORDER BY t.id) AS eid
    FROM time_records t WHERE t.kind='Work' AND t.work_entry IS NULL;
INSERT INTO entries(id,engagement,kind,actor,created,payload)
SELECT m.eid,t.engagement,'Work log',t.user,t.day||'T12:00:00',
 json_object('summary',t.label,'routine','Historical work','location','Unspecified','occurred',t.day||'T12:00','zone','Local date',
             'active',cast(t.minutes AS text),'waiting','0','internal_only',1-t.billable)
FROM legacy_map m JOIN time_records t ON t.id=m.tid;
UPDATE time_records SET work_entry=(SELECT eid FROM legacy_map WHERE tid=time_records.id) WHERE id IN (SELECT tid FROM legacy_map);
DROP TABLE legacy_map;
PRAGMA user_version=5;
