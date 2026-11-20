"""Replay all saved v6 test-pilot and dev resolutions; never generate or overwrite."""
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from servewell.audit import clean
from servewell.citations import labels_for, resolve_citations
from servewell.config import DATASET
from servewell.guardrails import GUARD_VERSION, check_resolution
from servewell.intake import IncomingTicket
from servewell.kb import load_chunks
from servewell.manifest import fingerprint
from servewell.outcome import resolve_outcome
from servewell.printer_policy import POLICY_VERSION, PrinterPolicy
from servewell.prompts import SYSTEM_RESOLUTION, SYSTEM_TRIAGE, Resolution, Triage
from servewell.requester import RENDER_VERSION

ROOT = Path(__file__).resolve().parents[1]
RUNS = ('frozen-v6-vertex', 'dev-snap-v6-31lite', 'dev-fresh-v6-31lite', 'dev-snap-v6-35lite', 'dev-fresh-v6-35lite')
DELIVERED = {'draft_guidance', 'draft_escalation'}


def replay(saved, policy):
    ticket = IncomingTicket.model_validate(saved['projection'])
    ids = saved['retrieval']['context_chunk_ids']
    context = [policy.chunks[cid] for cid in ids]
    resolution = Resolution.model_validate(saved['raw_resolution'])
    resolution, _ = resolve_citations(resolution, labels_for([asdict(c) for c in context]), 'resolution')
    triage = Triage.model_validate(saved['triage'])
    guard = check_resolution(resolution, route=triage.model_route, ticket=ticket,
        asset=saved['enrichment']['asset'], store=saved['enrichment'].get('store'), sla=saved['sla'],
        context=context, policy=policy, steps_already_tried=triage.steps_already_tried,
        triage=triage, task=saved['task'])
    outcome = resolve_outcome(triage, in_scope=True, top_score=100, guard=guard)
    draft = None
    if outcome.disposition=='draft_guidance':
        draft = {'requester_reply':guard.requester_text,'l1_work_note':guard.work_note}
    elif outcome.disposition=='draft_escalation':
        draft = {'escalation_package':guard.escalation,'l1_work_note':guard.work_note}
    return guard, outcome, draft


def main():
    directory = Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/'outputs/smoke/v7-fix-replay'
    directory.mkdir(parents=True,exist_ok=False)
    policy = PrinterPolicy(load_chunks(DATASET))
    records=[]
    report=['# Offline v6 saved-output replay through v7 deterministic guards',
        'Seen-case regression evidence, not new model outputs, routing accuracy, owner usability or a freeze. Post-test deterministic changes were authorized from R10 classes A–G. All 52 saved test-pilot task-ticket records are listed, including 31 eligible delivered drafts and all deferred/other results. Every saved resolution in all four v6 dev runs (both 3.1 and 3.5 trials) is replayed. No original outputs are edited.',
        'Guard-only replay fixes saved model routes and retrieved context, supplies original asset/store/SLA/visibility, and recomputes guard/route delivery precedence with in_scope=True/top_score=100. It does not rerun retrieval, intake gates or inference. Records without a resolution retain their old disposition with an explicit not-replayed cause. Inserted policy/collection quotes can come from loader-verified full KB outside retrieval. Prompts and schemas stay equal to frozen v6; future full request identity also includes a new experiment manifest marker, so prompt identity is not a promise of full request identity.']
    for run in RUNS:
        for path in sorted((ROOT/'outputs/eval'/run/'tickets').glob('*.json')):
            wrapper=json.loads(path.read_text(encoding='utf-8'))
            saved=wrapper['result']
            if run=='frozen-v6-vertex' and not wrapper.get('pilot'):
                continue
            if run!='frozen-v6-vertex' and not saved.get('raw_resolution'):
                continue
            before=saved['outcome']['disposition']
            case={'run':run,'case':path.stem,'pilot':wrapper.get('pilot',False),'before':before,'before_failure':saved['outcome']['failure_reason'],'before_draft':saved.get('draft')}
            if saved.get('raw_resolution'):
                guard,outcome,draft=replay(saved,policy)
                case.update({'after':outcome.disposition,'after_failure':outcome.failure_reason,
                    'guard':clean(asdict(guard)),'outcome':outcome.model_dump(),'after_draft':draft,'replayed':True})
                reasons=[d['reason'] for d in guard.dropped_steps+guard.dropped_criteria]+guard.package_errors
                if outcome.disposition=='deferred_to_human' and not reasons:
                    reasons=[f'insufficient actionable guidance ({guard.actionable_step_count})']
                case['causes']=sorted(set(reasons))
            else:
                case.update({'after':before,'after_failure':saved['outcome']['failure_reason'],'after_draft':saved.get('draft'),'replayed':False,'causes':['no saved model resolution; unchanged']})
            records.append(case)
            relative=Path(run)/(path.stem+'.json')
            (directory/relative).parent.mkdir(exist_ok=True)
            (directory/relative).write_text(json.dumps(case,ensure_ascii=False,indent=2),encoding='utf-8')
            report += [f"## {run} / {path.stem}",f"Before: {before} / {case['before_failure']}. After: {case['after']} / {case['after_failure']}. Causes: {', '.join(case['causes']) or 'none'}."]
            for heading,key in [('Before (saved v6)','before_draft'),('After (v7 replay)','after_draft')]:
                report += ['### '+heading,'```json\n'+json.dumps(case[key],ensure_ascii=False,indent=2)+'\n```']
            if case.get('guard'):
                report += ['Guard flags: '+', '.join(case['guard']['flags']), 'Dropped criteria/steps and package errors are retained in the [machine record]('+relative.as_posix()+').']
    counts={}
    for run in RUNS:
        cases=[x for x in records if x['run']==run]
        counts[run]={'records':len(cases),'replayed':sum(x['replayed'] for x in cases),
            'before_delivered':sum(x['before'] in DELIVERED for x in cases),'after_delivered':sum(x['after'] in DELIVERED for x in cases),
            'before_deferred':sum(x['before']=='deferred_to_human' for x in cases),'after_deferred':sum(x['after']=='deferred_to_human' for x in cases),
            'after_dispositions':dict(Counter(x['after'] for x in cases))}
    assert counts['frozen-v6-vertex']['records']==52 and counts['frozen-v6-vertex']['before_delivered']==31
    summary={'evidence_type':'offline seen-case guard replay; no model or usability measurement','versions':{'guard':GUARD_VERSION,'policy':POLICY_VERSION,'render':RENDER_VERSION},'prompts':{'triage':fingerprint(SYSTEM_TRIAGE),'resolution':fingerprint(SYSTEM_RESOLUTION)},'counts':counts,'cases':records}
    (directory/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    table=['| Run / population | Records | Replayed | Delivered v6 → v7 | Deferred v6 → v7 |','|---|---|---|---|---|']
    for run,c in counts.items():
        table.append(f"| {run} | {c['records']} | {c['replayed']} | {c['before_delivered']}/{c['records']} → {c['after_delivered']}/{c['records']} | {c['before_deferred']}/{c['records']} → {c['after_deferred']}/{c['records']} |")
    report[2:2]=['\n'.join(table)]
    (directory/'README.md').write_text('\n\n'.join(report)+'\n',encoding='utf-8')
    print(json.dumps(counts))


if __name__=='__main__':
    main()
