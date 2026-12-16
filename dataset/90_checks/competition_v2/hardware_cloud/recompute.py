"""Re-run the archived paired numerical programs under a new software identity."""
from __future__ import annotations
import argparse
from contextlib import redirect_stdout
import csv
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import time

HARDWARE = '04_experiments/runs/hardware_matched_reference_20260908_v1'
CLOUD = '01_docs/experiment_closeout_20260908/supporting/completion_20260909/cloud_analysis'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def put(path, value):
    with Path(path).open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def write_rows(path, rows):
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open('x', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)


def run(root, output_root, run_id):
    root, output_root = root.resolve(), output_root.resolve()
    if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,120}', run_id):
        raise ValueError('SAFE_NEW_RUN_ID_REQUIRED')
    if any(output_root.is_relative_to(root/p) for p in ['03_data', '04_experiments', '05_code', '01_docs']):
        raise ValueError('OUTPUT_MUST_NOT_OVERWRITE_FROZEN_SCIENTIFIC_INPUTS')
    out = output_root/run_id; out.mkdir(parents=True, exist_ok=False)
    tick = time.monotonic()
    hw, cloud = root/HARDWARE, root/CLOUD
    sources = [root/'05_code/experiments/remote_20260908/hardware_matched_analysis.py',
               cloud/'analyze_cloud.py', cloud/'verify_independently_v2.py', cloud/'reproduce.py']
    baseline = [hw/'hardware_local_comparison/analysis.json', hw/'hardware_local_comparison/per_circuit.csv',
                cloud/'summary.json', cloud/'per_circuit.csv', cloud/'independent_validation.json']
    before = {str(p.relative_to(root)): sha(p) for p in baseline}
    identity = dict(schemaVersion='qf.hardware-cloud-software-recompute.v2', run_id=run_id,
                    data_epoch=run_id+'-data-v1', created_at=datetime.now(timezone.utc).isoformat(),
                    execution_mode='LOCAL_OFFLINE_ARCHIVED_COUNTS_RECOMPUTATION', scientific_status='LOCAL_VERIFIED',
                    archive_status='NEW_SOFTWARE_VALIDATION_ARTIFACTS', release_status='NOT_RELEASED', external_calls=0,
                    parent_hardware_run_id=hw.name, parent_cloud_run_id=load(cloud/'summary.json')['run_id'],
                    implementation_sha256={str(p.relative_to(root)): sha(p) for p in sources},
                    validation_driver_sha256=sha(Path(__file__)), original_result_sha256=before)
    put(out/'identity.json', identity)
    hardware = module('registered_hardware_pair_analysis', sources[0])
    hardware.WS = root
    with (out/'hardware_recompute.log').open('x', encoding='utf-8') as stream, redirect_stdout(stream):
        result = hardware.analyze(hw, out/'hardware_full')
    known = load(hw/'hardware_local_comparison/analysis.json')
    assert result['records'] == known['records']
    assert result['family_results'] == known['family_results']
    assert sha(out/'hardware_full/per_circuit.csv') == before[str((hw/'hardware_local_comparison/per_circuit.csv').relative_to(root))]
    print(json.dumps({'check':'hardware_1000_recomputed', 'status':'PASS'}), flush=True)

    analysis = module('registered_cloud_pair_analysis', sources[1])
    analysis.WS = root
    plan = analysis.verify_parents()
    rows, failures, _, calibrations = analysis.load_rows()
    family_results = analysis.summarize(rows)
    known_cloud = load(cloud/'summary.json')
    assert family_results == known_cloud['family_results']
    assert failures == known_cloud['terminal_failures']
    assert calibrations == known_cloud['calibration_sha256']
    cloud_out = out/'cloud_paired'; cloud_out.mkdir()
    write_rows(cloud_out/'per_circuit.csv', rows)
    write_rows(cloud_out/'terminal_failures.csv', failures)
    assert sha(cloud_out/'per_circuit.csv') == sha(cloud/'per_circuit.csv')
    assert sha(cloud_out/'terminal_failures.csv') == sha(cloud/'terminal_failures.csv')
    put(cloud_out/'summary.json', {**identity, 'status':'PASS', 'valid_circuits':len(rows),
                                  'terminal_failures':failures, 'calibration_sha256':calibrations,
                                  'statistics':plan['statistics'], 'family_results':family_results,
                                  'parent_analysis_plan_sha256':sha(cloud/'analysis_plan.json'),
                                  'parent_source_manifest_sha256':sha(cloud/'source_manifest.json'),
                                  'per_circuit_sha256':sha(cloud_out/'per_circuit.csv')})
    print(json.dumps({'check':'cloud_999_recomputed', 'status':'PASS'}), flush=True)

    # The independent archived checker writes one new report beside its inputs.
    # Give it byte-identical copies of the eight required validation inputs and
    # keep its original source module and all original scientific files intact.
    independent = out/'independent'; independent.mkdir()
    copies = []
    for name in ['analysis_plan.json', 'source_manifest.json', 'summary.json', 'per_circuit.csv',
                 'terminal_failures.csv', 'analyze_cloud.py', 'verify_independently.py', 'validation_plan_v2.json']:
        source, destination = cloud/name, independent/name
        shutil.copyfile(source, destination)
        assert sha(source)==sha(destination)
        copies.append(dict(source_path=str(source.relative_to(root)), target_path=str(destination.relative_to(out)),
                           sha256=sha(source), bytes=source.stat().st_size, transform='BYTE_IDENTICAL_VALIDATION_INPUT'))
    put(out/'copied_validation_inputs.json', {'records':copies})
    checker = module('registered_independent_cloud_pair_validation', sources[2])
    checker.WS, checker.OUT = root, independent
    with (out/'independent_recompute.log').open('x', encoding='utf-8') as stream, redirect_stdout(stream):
        checker.verify()
    check = load(independent/'independent_validation.json')
    assert check['state']=='PASS'
    assert before=={str(p.relative_to(root)):sha(p) for p in baseline}
    report = {**identity, 'status':'PASS', 'hardware_full_circuits':1000,
              'hardware_full_family_sizes':{k:v['circuits'] for k,v in result['family_results'].items()},
              'hardware_full_shots':result['hardware_shots'], 'local_full_finite_shots':result['local_finite_shots'],
              'cloud_valid_circuits':len(rows), 'cloud_terminal_failed_circuits':len(failures),
              'cloud_family_sizes':{k:v['valid_circuits'] for k,v in family_results.items()},
              'cloud_family_blocks':check['family_blocks'], 'matched_shots':check['shots_conserved'],
              'parent_files_sha_checked':check['source_files_sha_checked'],
              'independent_metrics_recomputed':check['per_circuit_metrics_recomputed'],
              'maximum_absolute_discrepancy':check['maximum_absolute_discrepancy'],
              'hardware_full_csv_exactly_reproduced':True, 'cloud_csv_exactly_reproduced':True,
              'family_point_estimates_and_conditional_intervals_exactly_reproduced':True,
              'original_results_unchanged':True, 'elapsed_seconds':time.monotonic()-tick,
              'hardware_counts_order':[1,2,8,9,15,16], 'logical_counts_order':[0,1,2,3,4,5],
              'probability_vector_columns':[5,4,3,2,1,0], 'hardware_statistics':result['statistics'],
              'cloud_statistics':plan['statistics'], 'terminal_failures':failures}
    put(out/'acceptance.json', report)
    put(out/'output_manifest.json', {'files':[dict(path=str(p.relative_to(out)),bytes=p.stat().st_size,sha256=sha(p))
                                            for p in sorted(out.rglob('*')) if p.is_file()]})
    print(json.dumps({k:report[k] for k in ['status','run_id','cloud_family_sizes','matched_shots','maximum_absolute_discrepancy','elapsed_seconds']},ensure_ascii=False),flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data-root',type=Path,required=True)
    parser.add_argument('--output-root',type=Path,required=True)
    parser.add_argument('--run-id',required=True)
    args=parser.parse_args()
    run(args.data_root,args.output_root,args.run_id)
