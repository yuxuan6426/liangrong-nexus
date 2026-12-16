"""Create standalone QCIS files from SHA-bound, locally verified target receipts."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from research_common import digest, write_json, utc


def extract_qcis(parent, output, expected_sha):
    text = parent['qcis']
    raw = text.encode('utf-8')
    if hashlib.sha256(raw).hexdigest() != expected_sha or not raw or len(raw) > 8388608:
        raise ValueError('EXACT_QCIS_FIELD_SHA')
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as f:
        f.write(raw)
    return {'path': str(path), 'sha256': digest(path), 'bytes': len(raw)}


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    if output.exists():
        raise FileExistsError('NEW_HARDWARE_PACKAGE_DIRECTORY')
    summary_path = root / 'preproduction_summary_v2.json'
    logical_path = root / 'logical_preproduction.json'
    summary = json.loads(summary_path.read_text())
    logical = json.loads(logical_path.read_text())
    if digest(logical_path) != summary['logical_sha256']:
        raise ValueError('LOGICAL_PACKAGE_PARENT')
    if summary['target_artifact_count'] != 2000 or summary['logical_count'] != 1000 or summary['resources']['hardware_write_requests']:
        raise ValueError('PREPRODUCTION_COUNTS')
    records = []
    for item in summary['target_artifacts']:
        source = Path(item['path']).resolve()
        if not source.is_relative_to(root) or digest(source) != item['sha256']:
            raise ValueError('TARGET_RECEIPT_PARENT')
        row = json.loads(source.read_text())
        if row['target'] not in ['tianyan176', 'tianyan-287'] or row['sdk_total_variation'] > 1e-8 or row['hardware_write_requests']:
            raise ValueError('TARGET_EQUIVALENCE_AND_IDENTITY')
        expected_job = row['target'] + '__' + row['logical_id']
        if expected_job != item['job_id']:
            raise ValueError('UNIQUE_TARGET_LOGICAL_PAIR')
        exported = extract_qcis(row, output / 'reference_mappings' / row['target'] / (row['logical_id'] + '.qcis'), item['qcis_sha256'])
        exported['path'] = str(Path(exported['path']).relative_to(output))
        records.append(dict(exported, job_id=item['job_id'], target=row['target'], logical_id=row['logical_id'],
            family=row['family'], parent_receipt_path=str(source.relative_to(root)), parent_receipt_sha256=item['sha256'],
            topology_snapshot_sha256=row['machine_config_sha256'], sdk_total_variation=row['sdk_total_variation']))
    if len({row['job_id'] for row in records}) != 2000:
        raise ValueError('TARGET_PAIR_CARDINALITY')
    logical_records = []
    for row in logical['logical_circuits']:
        exported = extract_qcis(row, output / 'frozen_logical' / (row['logical_id'] + '.qcis'), row['qcis_sha256'])
        exported['path'] = str(Path(exported['path']).relative_to(output))
        logical_records.append(dict(exported, logical_id=row['logical_id'], family=row['family']))
    if len({row['logical_id'] for row in logical_records}) != 1000:
        raise ValueError('LOGICAL_CARDINALITY')
    batches = summary['atomic_batches']
    for target in ['tianyan176', 'tianyan-287']:
        ids = [j for b in batches if b['target'] == target for j in b['job_ids']]
        produced = {row['job_id'] for row in records if row['target'] == target}
        if len(ids) != 1000 or len(set(ids)) != 1000 or set(ids) != produced or any(len(b['job_ids']) != 5 for b in batches if b['target'] == target):
            raise ValueError('ATOMIC_BATCH_PARTITION')
    write_json(output / 'atomic_batches.json', {'campaign_id': logical['campaign_id'], 'batches': batches,
        'preproduced': 2000, 'sent': 0, 'accepted': 0, 'terminal': 0,
        'execution_status': 'PREPRODUCTION', 'shots': 'FREEZE_AT_RECOVERY_WITH_FREE_QUOTA'})
    write_json(output / 'manifest.json', {'schema_version': 'qf.standalone-hardware-preproduction.v1',
        'campaign_id': logical['campaign_id'], 'created_at': utc(), 'implementation_sha256': digest(__file__),
        'summary_sha256': digest(summary_path), 'logical_parent_sha256': digest(logical_path),
        'logical_circuits': logical_records, 'target_circuits': records,
        'atomic_batches_sha256': digest(output / 'atomic_batches.json'),
        'mapping_role': 'PREPRODUCTION_REFERENCE_TOPOLOGY', 'hardware_submissions': 0,
        'recovery_freeze': ['availability and current calibration', 'physical mapping and measurement order',
                            'zero-fee quota, total shots and concurrency', 'fresh resource gate and durable first-submit intent'],
        'scientific_status': 'LOCAL_VERIFIED', 'execution_stage': 'PREPRODUCTION_COMPLETE'})
    (output / 'README.md').write_text('# 双目标QCIS预制包\n\n本包包含1,000条冻结逻辑线路、两类各1,000份参考物理映射，以及每批5条的400个原子批次。manifest.json逐份绑定QCIS字节、来源回执、拓扑快照和SDK等价误差。atomic_batches.json分别记录预制、发送、受理及终态计数。\n\n恢复时依据可用性、当次校准、免费额度和实测资源冻结物理映射、shots与并发。首提交使用对应运行身份、资源门禁、持久化intent和一次性回执。未知回执由其原运行身份继续对账。\n', encoding='utf-8')
    return {'logical_circuits': 1000, 'target_circuits': 2000, 'atomic_batches': len(batches),
            'manifest_sha256': digest(output / 'manifest.json'), 'hardware_submissions': 0}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    print(json.dumps(run(args.root, args.output)))
