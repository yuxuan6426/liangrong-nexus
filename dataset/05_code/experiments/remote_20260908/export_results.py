"""Export scientific products to a Git result checkout using a frozen retrieval plan."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
from research_common import digest,write_json,utc


def export(plan_path):
    plan=json.loads(plan_path.read_text());root=Path(plan['campaign_root']).resolve()
    checkout=Path(plan['result_checkout']).resolve();destination=checkout/plan['destination_prefix']
    if not destination.resolve().is_relative_to(checkout):raise ValueError('RESULT_DESTINATION')
    rows=[]
    for item in plan['include']:
        path=root/item
        if not path.resolve().is_relative_to(root):raise ValueError('CAMPAIGN_SOURCE')
        if not path.exists():raise FileNotFoundError(item)
        files=sorted(p for p in path.rglob('*') if p.is_file()) if path.is_dir() else [path]
        for source in files:
            relative=source.relative_to(root)
            if any(part.startswith('.env') or part in ['python_overlay','implementation','__pycache__'] for part in relative.parts):
                raise ValueError('EXPORT_RUNTIME_OR_CREDENTIAL')
            if relative.parts[:2] in [('data','raw'),('data','clean')] or (relative.parts[0]=='derived' and source.suffix=='.npz'):
                raise ValueError('DOWNLOADED_MARKET_DATA_REMOTE_ONLY')
            if source.suffix not in ['.json','.jsonl','.csv','.npz','.parquet','.md','.txt','.log','.qcis']:
                continue
            size=source.stat().st_size
            if size>8388608:raise ValueError('RESULT_SHARD_LIMIT:'+str(relative))
            target_relative=relative.with_suffix('.txt') if source.suffix=='.log' else relative
            target=destination/target_relative;before=digest(source)
            if target.exists():
                if digest(target)!=before:raise FileExistsError('RESULT_IMMUTABILITY:'+str(target_relative))
            else:
                target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
            if digest(source)!=before or digest(target)!=before:raise ValueError('SOURCE_CHANGED_DURING_EXPORT')
            rows.append({'source_path':str(source),'path':str(target_relative),'source_sha256':before,'sha256':before,
                'bytes':size,'transformation':'LOG_SUFFIX_TO_TEXT' if source.suffix=='.log' else 'BYTE_IDENTICAL',
                'role':'GENERATED_SCIENTIFIC_PRODUCT_OR_PROVENANCE_INDEX'})
    if len({r['path'] for r in rows})!=len(rows):raise ValueError('DUPLICATE_RETRIEVAL_ITEM')
    directory=destination/'retrieval_manifests'/plan['phase'];parts=[]
    for offset in range(0,len(rows),256):
        path=directory/(f'part_{offset//256:03d}.json')
        write_json(path,{'records':rows[offset:offset+256]})
        parts.append({'path':path.name,'sha256':digest(path),'records':len(rows[offset:offset+256])})
    write_json(directory/'index.json',{'phase':plan['phase'],'created_at':utc(),'plan_sha256':digest(plan_path),
        'records':len(rows),'bytes':sum(r['bytes'] for r in rows),'parts':parts,
        'market_raw_clean':'REMOTE_ONLY','generated_graphs_risk_readouts_predictions_circuits':'RETRIEVED_WHEN_LISTED',
        'implementation_sha256':digest(__file__)})
    shutil.copyfile(plan_path,directory/'retrieval_plan.json')
    print(json.dumps({'state':'RESULTS_EXPORTED','phase':plan['phase'],'records':len(rows),'bytes':sum(r['bytes'] for r in rows)}))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);export(p.parse_args().plan)
