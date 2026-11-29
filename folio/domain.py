"""Record definitions shared by validation, forms, reports and starter files."""
ROLES = ('Client owner', 'Approver', 'Operator', 'Temporary consultant')
AUTHORITY = ROLES[:2]
MANAGE = ('Client owner', 'Temporary consultant')
STATUS = ('Planned', 'Next', 'Underway', 'With client', 'Awaiting decision', 'At risk', 'Done', 'Skipped')
KINDS = ('Map intake', 'Define routing', 'Confirm coverage', 'Test routine', 'Hand over', 'Check readiness', 'Plan work', 'Review evidence', 'Document routine', 'Review outcomes')
RESET = [
    'Confirm access and deputies', 'Agree on the handover outcome', 'Verify a service end to end',
    'Triage the support queue', 'Map service dependencies', 'Record a baseline',
    'Schedule routine maintenance', 'Write deputy instructions', 'Standardize a request',
    'Agree on change authority', 'Observe a client-run routine', 'Record supplier deadlines',
    'Check the support inventory', 'Define device maintenance', 'Review renewals',
    'Review midpoint evidence', 'Assign actionable alerts', 'Investigate repeat cases',
    'Trace access changes', 'Prepare service updates', 'Locate operator instructions',
    'Document decision rules', 'Test absence cover', 'Check the request route',
    'Retest failed routines', 'Prioritize deferred work', 'Assemble handover evidence',
    'Rehearse with a deputy', 'Transfer consultant-owned tasks', 'Review acceptance conditions',
    'Hand over to the client'
]
# Each field has a stable key, a display label, and a control type. A star means required.
def field(key, label, control='text'):
    return (key.lstrip('*'), label, control, key.startswith('*'))

F = field
REF = F('reference', 'Approved evidence link (internal)', 'url')
NOTE = F('private_note', 'Restricted note (internal)', 'textarea')
TICKET = F('ticket', 'Ticket or calendar ID')
LOC = F('*location', 'Location')
OWNER = F('*owner', 'Action owner')
DATE = F('*due', 'Needed by', 'date')
CRIT = F('*criteria', 'Closure criteria')
ROUTINE = F('*routine', 'Routine or deliverable')
SUMMARY = F('*summary', 'Summary')
SCHEMAS = {
 'Work log': [SUMMARY, ROUTINE, LOC, F('requester','Requested by'), F('*occurred','Work date and time','datetime-local'), F('*zone','Time zone'), F('active','Active minutes','number'), F('waiting','Waiting minutes','number'), F('remaining','Remaining work'), F('impact','Impact'), F('next','Next decision'), TICKET, REF, NOTE],
 'Decision': [SUMMARY,F('*state','Decision state',('Requested','Acknowledged','Approved','Declined')), F('owner','Decision owner'),F('due','Decision due','date'),F('reason','Reason'),TICKET,NOTE],
 'Verification': [ROUTINE, LOC,F('*operator','Operator role'),F('*method','Method',('Live test','Walkthrough','Not tested')),F('*result','Result',('Passed','Failed','Discussed','Untested')),F('*expected','Expected result'),F('*observed','Observed result'),F('*source','Source'),F('*assistance','Assistance',('Independent','Assisted','Not applicable')),F('retest','Retest of','verification'),TICKET,REF,NOTE],
 'Acceptance': [F('*verification','Verification record','verification'), F('*summary','Accepted scope or decision'), F('*state','Client decision',('Accepted','Accepted with conditions','Deferred','Declined')),F('condition','Related condition','condition'),NOTE],
 'Condition': [SUMMARY,LOC,OWNER,DATE,CRIT,F('*next','Next action'),TICKET,REF,NOTE],
 'Condition closure': [F('*condition','Open condition','open_condition'), F('*summary','Evidence that criteria were met'),REF],
 'Schedule': [SUMMARY,F('*type','Schedule type',('Maintenance window','Change freeze','Test window','Vendor promised response','Vendor deadline','Client decision deadline')),F('*at','Scheduled date and time','datetime-local'),F('*zone','Time zone'),F('*source','Source'),F('tester','Tester'),LOC,OWNER,TICKET],
 'Vendor update': [SUMMARY,F('*state','Vendor ticket state',('Open','Waiting','Closed')),TICKET,LOC,NOTE],
 'Scope change': [F('*summary','Scope change'),F('*reason','Reason'),F('decision','Related decision','decision'),F('next','Effect on next actions')],
 'Contact': [F('*name','Work contact name'),F('*role','Engagement role'),F('*duty','Responsibility',('Primary contact','Deputy','Decision authority','Contributor')),F('work_contact','Work contact details'),F('covers','Deputy for'),LOC],
 'Review plan': [F('*first','First routine'),F('*second','Second routine'),F('third','Third routine'),F('*reason','Selection or reprioritization reason'),OWNER,DATE],
 'Follow-up': [F('*plan','Review plan','review_plan'),ROUTINE,F('*baseline','Handover baseline'),F('*current','Current practice'),F('*deputy','Deputy or operator'),F('*entry','Starting ticket or calendar entry'),F('*access','Instruction access',('Found and used','Stale link','Intentional restriction','Missing access')),F('*next','Next action'),OWNER,F('*due','Retest date','date'),CRIT,REF,NOTE]
}
GROUPS = {
 'Scope':(), 'Work plan':(), 'Delivered work':('Work log',), 'Decisions':('Decision',),
 'Verification':('Verification',), 'Client acceptance':('Acceptance',),
 'Conditions and next actions':('Condition','Condition closure'), 'Schedule':('Schedule',),
 'Vendor updates':('Vendor update',), 'Change history':('Scope change','Step change'),
 'Review':('Review plan','Follow-up')
}
REPORTS = ('Status','Final','Handover','Follow-up')
STARTERS = {'Zero-Day':'Schedule','Engagement plan':'Scope change','Work log':'Work log','Decision':'Decision','Test':'Verification','Retest':'Verification','Status':'Status','Handover':'Handover','Follow-up':'Follow-up'}

SCHEMAS['Blocker']=[SUMMARY,F('*requested','Request date','date'),OWNER,DATE,TICKET,F('*impact','Impact'),F('*mitigation','Mitigation'),F('escalation','Escalation'),F('*continuing','Work that can continue'),F('resolution','Resolution'),F('*state','State',('Open','Resolved')),NOTE]
SCHEMAS['Agreement change']=[SUMMARY,F('*decision','Approved decision','decision'),F('*reason','Reason'),F('scope','Revised scope'),F('cost','Agreed price change (minor currency units)'),F('schedule','Revised schedule'),F('*reference_id','Agreement reference')]
SCHEMAS['Document index']=[F('*summary','Document title'),OWNER,F('*entry','Customer ticket or catalog ID'),F('location','Customer storage location'),REF]
SCHEMAS['Access closeout']=[SUMMARY,OWNER,DATE,F('*state','Access status',('Pending','Returned','Revoked')),TICKET]
GROUPS['Conditions and next actions']+=('Blocker','Access closeout')
GROUPS['Change history']+=('Agreement change',)
GROUPS['Delivered work']+=('Document index',)
STARTERS.update({'Discovery':'Work log','Kickoff':'Schedule','Change':'Agreement change','Blocker':'Blocker','Acceptance':'Acceptance'})


SCHEMAS['Blocker resolution']=[F('*blocker','Original blocker','blocker'),SUMMARY,F('*resolved','Resolution date','date'),OWNER,TICKET]
GROUPS['Conditions and next actions']+=('Blocker resolution',)

