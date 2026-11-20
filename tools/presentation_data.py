"""One saved-report adapter for the final deck's swappable result values."""
import argparse
import json
import re
from decimal import Decimal
from math import ceil
from pathlib import Path
from statistics import median

from servewell.kb import load_chunks

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('candidate')
    parser.add_argument('--provisional',action='store_true')
    parser.add_argument('--review')
    parser.add_argument('--tests', required=True, help='Dated full-suite result supplied by the operator')
    args=parser.parse_args()
    reports=json.loads((ROOT/f'outputs/smoke/{args.candidate}-report.json').read_text())['reports']
    r,e=reports
    ledger=[json.loads(s) for s in (ROOT/'outputs/spend/ledger.jsonl').read_text().splitlines()]
    reserved={x['reservation_id']:x['run_id'] for x in ledger if x['event']=='spend_reserved'}
    cost=sum((Decimal(x['charged_usd']) for x in ledger if x['event']=='spend_completed' and reserved.get(x['reservation_id'])==r['run_id']),Decimal(0))
    data={'candidate':args.candidate,'provisional':args.provisional,'report':f'outputs/smoke/{args.candidate}-report.json','routing':r['routing'],'retrieval':r['retrieval'],'guidance':r['guidance'],'latency':r['latency_seconds'],'attempts':r['accounting']['reserved_attempts'],'cost_usd':str(cost),'edge':e['edge'],'edge_latency':e['latency_seconds'],'failures':r['failures']}
    chunks = load_chunks()
    sizes = [len(chunk.text) for chunk in chunks]
    data['kb'] = {
        'docs': len({chunk.doc_id for chunk in chunks}),
        'chunks': len(chunks),
        'median_characters': median(sizes),
        'max_characters': max(sizes),
        'median_estimated_tokens': ceil(median(sizes) / 4),
    }
    fresh = r['retrieval']['fresh']['overall']
    data['context'] = {
        key: fresh[key]
        for key in ('mean_context_chunks', 'mean_estimated_tokens', 'dropped_chunks_total')
    }
    data['tests'] = args.tests
    if args.review:
        text=(ROOT/args.review).read_text(encoding='utf-8')
        sample=re.search(r'Seeded sample: (\d+)/(\d+) usable',text)
        pool=re.search(r'Full eligible pool: (\d+)/(\d+) usable',text)
        assert sample and pool,'Independent review summary not found'
        data['review']={'source':args.review,'sample_usable':int(sample[1]),'sample_n':int(sample[2]),'pool_usable':int(pool[1]),'pool_n':int(pool[2])}
    (ROOT/'presentation/results-data.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
    print('Saved deck data for',args.candidate,'provisional='+str(args.provisional))


if __name__=='__main__':
    main()
