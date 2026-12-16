"""Verify delivered processed inputs and load the frozen experiment data interfaces."""
from __future__ import annotations
import argparse
import gc
import hashlib
import json
from pathlib import Path
import re
import time

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        while block:=f.read(1024*1024):
            h.update(block)
    return h.hexdigest()

def load(path):
    return json.loads(Path(path).read_text())

def within(root, relative):
    rel=Path(relative)
    if rel.is_absolute() or '..' in rel.parts or any(x.startswith('.env') for x in rel.parts):
        raise ValueError('EXPECTED_RELATIVE_DATA_PATH')
    target=root/rel
    if not target.resolve().is_relative_to(root) or any(p.is_symlink() for p in [target,*target.parents] if p!=root.parent):
        raise ValueError('REGULAR_DATA_PATH_REQUIRED')
    return target

def verify(root, coverage, workspace):
    import numpy as np
    from stock_task import load_panels
    from stock_finance import load_finance_panels
    root,workspace=Path(root).resolve(),Path(workspace).resolve()
    manifest=load(coverage)
    records=manifest['records']
    if len({x['path'] for x in records})!=len(records):
        raise ValueError('UNIQUE_DATA_PATHS_REQUIRED')
    for record in records:
        p=within(root,record['path'])
        if p.stat().st_size!=record['bytes'] or digest(p)!=record['sha256']:
            raise ValueError('DELIVERED_DATA_IDENTITY:'+record['path'])
    index_rows=[]
    for name in ['market_index.json','universe_index.json']:
        index=load(root/'data'/name)
        for row in index['records']:
            if row['status']!='SUCCESS':
                raise ValueError('CLEAN_TABLE_COMPLETION')
            table=root/'data'/row['path']
            obj=load(table)
            if digest(table)!=row['sha256'] or len(obj['rows'])!=row['rows'] or obj['api']!=row['api']:
                raise ValueError('CLEAN_TABLE_CONTRACT')
            for parent in obj['parents']:
                if not re.fullmatch('[a-f0-9]{64}',parent['sha256']):
                    raise ValueError('SOURCE_PARENT_SHA')
            index_rows.append((row['path'],row['rows'],len(obj['parents'])))
    if len(set(x[0] for x in index_rows))!=len(index_rows):
        raise ValueError('UNIQUE_CLEAN_TABLES')
    panels_root=root/'derived/stock_v1'
    panel_manifest=load(panels_root/'manifest.json')
    data=load_panels(panels_root)
    shape=(len(panel_manifest['dates']),len(panel_manifest['assets']))
    if data['features'].shape!=(*shape,len(panel_manifest['features'])):
        raise ValueError('FEATURE_PANEL_AXES')
    np.testing.assert_array_equal(data['dates'].astype(str),panel_manifest['dates'])
    if len(set(data['assets'].tolist()))!=shape[1]:
        raise ValueError('UNIQUE_ASSET_AXIS')
    if not np.all(np.isfinite(data['features'][data['feature_valid']])):
        raise ValueError('FEATURE_VALIDITY_MASK')
    if not np.all(np.isfinite(data['labels'][data['label_valid']])):
        raise ValueError('LABEL_VALIDITY_MASK')
    panel_dates=[str(data['dates'][0]),str(data['dates'][-1])]
    del data
    gc.collect()
    finance=load_finance_panels(panels_root)
    if finance['open'].shape!=shape:
        raise ValueError('FINANCE_PANEL_AXES')
    del finance
    gc.collect()
    stock=load(root/'stock_v1/freeze.json')
    if stock['data_manifest_sha256']!=digest(panels_root/'manifest.json'):
        raise ValueError('GRAPH_DATA_PARENT')
    if stock['mapping_selection_sha256']!=digest(root/'results/E02_mapping_v1/selection.json'):
        raise ValueError('MAPPING_SELECTION_PARENT')
    f1=load(root/'finance_v1/freeze.json')
    f2=load(root/'finance_actions_v2/freeze.json')
    for freeze in [f1,f2]:
        if freeze['data_manifest_sha256']!=digest(panels_root/'manifest.json') or freeze['stock_freeze_sha256']!=digest(root/'stock_v1/freeze.json'):
            raise ValueError('FINANCIAL_DATA_PARENT')
        if freeze['campaign_sha256']!=digest(root/'inputs/campaign.json'):
            raise ValueError('CAMPAIGN_PARENT')
    if f2['legacy_finance_freeze_sha256']!=digest(root/'finance_v1/freeze.json'):
        raise ValueError('CORPORATE_ACTION_PREDECESSOR')
    remote_root=Path(manifest['source_root'])
    event_path=Path(f2['event_manifest_path'])
    event_local=root/event_path.relative_to(remote_root) if event_path.is_absolute() else root/event_path
    if digest(event_local)!=f2['event_manifest_sha256']:
        raise ValueError('CORPORATE_ACTION_EVENTS')
    # The original six-asset dataset is already versioned in the algorithm workspace.
    d02=workspace/'03_data/ready/d02/core6_model_inputs'
    required=['protocol.json','splits.csv','transformed_features.parquet','random_graph_audit.csv',
              'graph_arrays.npz','anchors.csv','features.parquet','labels.parquet','summary.json','scalers.json']
    external=[{'path':str((d02/name).relative_to(workspace)),'bytes':(d02/name).stat().st_size,'sha256':digest(d02/name)} for name in required]
    for name in ['03_data/ready/d02/execution/holding_daily.parquet','03_data/ready/d02/execution_protocol.json']:
        path=workspace/name
        external.append({'path':name,'bytes':path.stat().st_size,'sha256':digest(path)})
    return {'schema_version':'qf.processed-rebuild-validation.v1','state':'PASS',
        'observed_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'campaign_id':manifest['campaign_id'],'coverage_manifest_sha256':digest(coverage),
        'processed_files_verified':len(records),'processed_bytes_verified':sum(x['bytes'] for x in records),
        'clean_tables':len(index_rows),'clean_table_rows':sum(x[1] for x in index_rows),
        'raw_parent_reference_records':sum(x[2] for x in index_rows),
        'raw_parent_verification_location':'REMOTE_ORIGINAL_ARCHIVE',
        'local_raw_payload_files':len(list((root/'data/raw').rglob('*'))) if (root/'data/raw').exists() else 0,
        'monthly_panels':len(panel_manifest['shards']),'dates':shape[0],'assets_union':shape[1],
        'features':len(panel_manifest['features']),'date_range':panel_dates,
        'original_model_input_loaders':['stock_task.load_panels','stock_finance.load_finance_panels'],
        'graph_finance_corporate_action_parent_bindings':'PASS','existing_d02_prerequisites':external,
        'external_provider_calls':0,'new_model_comparisons':0}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--campaign-root',type=Path,required=True)
    p.add_argument('--coverage',type=Path,required=True)
    p.add_argument('--workspace',type=Path,required=True)
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    result=verify(a.campaign_root,a.coverage,a.workspace)
    text=json.dumps(result,ensure_ascii=False,indent=2)+'\n'
    if a.output:
        a.output.parent.mkdir(parents=True,exist_ok=True)
        with a.output.open('x') as f:
            f.write(text)
    print(text)
if __name__=='__main__':
    main()
