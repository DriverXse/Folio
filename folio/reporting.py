import csv
import io
import json
import re
from .domain import GROUPS, SCHEMAS
from .store import entries, steps

def section_selection(eng, kind):
    saved = json.loads(eng['sections'])
    if isinstance(saved, dict) and kind in saved:
        return saved[kind]
    defaults = saved if isinstance(saved, list) else list(GROUPS)
    if kind == 'Follow-up':
        return [s for s in defaults if s in ('Scope', 'Client acceptance', 'Conditions and next actions', 'Review')]
    return defaults

def share_text(value):
    return re.sub(r'(?i)\b(?:[a-z][a-z0-9+.-]*://|mailto:|www\.)[^\s<>]+','[link omitted]',str(value))

def report(db,eng,client,kind,audience,selected):
    internal=audience=='Internal'
    facts=entries(db,eng['id'])
    closed={str(r['data']['condition']) for r in facts if r['kind']=='Condition closure'}
    resolved={str(r['data']['blocker']) for r in facts if r['kind']=='Blocker resolution'}
    sections={}
    for section,kinds in GROUPS.items():
        if section not in selected: continue
        rows=[]
        if section=='Scope':
            rows=[{'Original scope':eng['scope'],'Agreed outcome':eng['outcome'],'Client lead':eng['lead'],'Locations':eng['locations'],'Start':eng['start'],'Due':eng['end']}]
        elif section=='Work plan':
            for s in steps(db,eng['id']):
                rows.append({'Step':s['title'],'Status':s['status'],'Detail':s['detail'],'Location':s['location'],'Owner':s['owner'],'Original date':s['original'],'Due':s['due'],'Fallback':s['fallback']})
        for r in reversed(facts):
            if r['kind'] not in kinds or r['data'].get('internal_only'): continue
            row={'Record':f"{r['kind']} #{r['id']}",'Recorded by':r['author'],'Recorded at':r['created']}
            labels={k:label for k,label,_,_ in SCHEMAS.get(r['kind'],[])}
            for k,v in r['data'].items():
                if k in ('private_note','reference') and not internal: continue
                row[labels.get(k,k.replace('_',' ').title())]=v
            if r['kind']=='Blocker' and str(r['id']) in resolved:row['State']='Resolved'
            if r['kind']=='Condition':row['Status']='Closed' if str(r['id']) in closed else 'Open'
            rows.append(row)
        if rows:
            sections[section]=[{k:(str(v) if internal else share_text(v)) for k,v in row.items() if v not in ('',None)} for row in rows]
    clean=str if internal else share_text
    return {'client':clean(client),'engagement':clean(eng['name']),'code':eng['code'],'report':kind,'audience':audience,'sections':sections}

def csv_report(doc):
    out=io.StringIO(newline='')
    writer=csv.writer(out)
    writer.writerow(['Client','Engagement','Report','Audience','Section','Record','Field','Value'])
    for section,rows in doc['sections'].items():
        for i,row in enumerate(rows,1):
            for k,v in row.items():
                cells=[doc['client'],doc['engagement'],doc['report'],doc['audience'],section,i,k,v]
                writer.writerow([("'"+s if isinstance(s,str) and s.lstrip().startswith(('=','+','-','@')) else s) for s in cells])
    return out.getvalue()


