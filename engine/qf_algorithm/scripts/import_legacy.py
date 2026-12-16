"""Reproducible, narrowly scoped import of the registered numerical implementation."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import os

HERE = Path(__file__).resolve().parents[1]
WORKSPACE = next((p for p in HERE.parents if (p / '05_code/experiments/remote_20260908').is_dir()), None)
if WORKSPACE is None:
    raise FileNotFoundError('Run this source-import utility inside the complete algorithm workspace')
LEGACY = HERE / 'qf_algorithm/legacy'
SOURCES = WORKSPACE / '05_code/experiments/remote_20260908'
MODULES = ['bridge', 'quantum_features', 'graph_head', 'stock_task', 'stock_cache', 'stock_heads',
           'stock_finance', 'stock_finance_actions', 'stock_report', 'stock_finite_shots',
           'run_e01', 'run_e02', 'research_common', 'quantum_search', 'hardware_matched_analysis']
records = []

def sha(data):
    return hashlib.sha256(data).hexdigest()

def save(source, target, transform=None):
    raw = source.read_bytes()
    data = transform(raw.decode('utf-8')).encode('utf-8') if transform else raw
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    source_repo = WORKSPACE if source.is_relative_to(WORKSPACE) else WORKSPACE.parent / 'Q-Fintelligence'
    records.append({'source_repository': source_repo.name, 'source_path': source.relative_to(source_repo).as_posix(), 'source_sha256': sha(raw),
                    'source_bytes': len(raw), 'target_path': Path(os.path.relpath(target, HERE)).as_posix(),
                    'target_sha256': sha(data), 'target_bytes': len(data),
                    'transform': 'RELATIVE_IMPORT_AND_PORTABLE_PATH_ADAPTATION' if data != raw else 'BYTE_IDENTICAL',
                    'evidence_role': 'VERSIONED_ALGORITHM_SOURCE', 'license': 'TEAM_SOURCE_REVIEW_DISTRIBUTION',
                    'redaction_status': 'NO_CREDENTIAL_OR_PERSONAL_FORM_INPUT'})

def imports(text):
    for name in MODULES + ['local_noise']:
        text = re.sub(r'(?m)^(\s*)from ' + name + r' import ', r'\1from .' + name + ' import ', text)
        text = re.sub(r'(?m)^(\s*)import ' + name + r' as (\w+)', r'\1from . import ' + name + r' as \2', text)
    text = re.sub(r'(?m)^sys\.path\.insert.*\n', '', text)
    return text

for name in MODULES:
    save(SOURCES / (name + '.py'), LEGACY / (name + '.py'), imports)
save(WORKSPACE / '05_code/simulation/local_noise.py', LEGACY / 'local_noise.py')
(LEGACY / '__init__.py').write_text('"""Registered numerical kernels; provenance is distributed alongside the package."""\n')
for name in ['qas30_protocol', 'qas30_tianyan', 'qas30_production_transport', 'qas30_experiment',
             'qas30_local_features', 'qas30_scoring', 'qas30_observation', 'qas30_mapping',
             'qas30_extensions', 'qas30_drift', 'qas30_extension_runtime', 'v53_jcs', 'v53_qaoa',
             'v53_tianyan', 'qgnn_m4', 'qgnn_m2', 'p07_qaoa', 'v42_m3_training']:
    source = WORKSPACE / '05_code/source/workers/quantum/src/qf_quantum_worker' / (name + '.py')
    if source.exists():
        save(source, LEGACY / 'quantum_worker' / source.name,
             lambda text: text.replace('from qf_quantum_worker', 'from qf_algorithm.legacy.quantum_worker').replace(
                 'PROJECT_ROOT = Path(__file__).resolve().parents[4]', 'PROJECT_ROOT = Path(os.environ.get("QF_DATA_ROOT", Path.cwd())).resolve()'))
(LEGACY / 'quantum_worker/__init__.py').write_text('"""Original governed QAS30 worker contracts."""\n')
save(WORKSPACE / '05_code/source/reference/control-plane/qas30-ai-selector.ts', HERE / 'contracts/qas30-ai-selector.ts')
save(WORKSPACE / '05_code/source/packages/contracts/src/qas30.ts', HERE / 'contracts/qas30.ts')
for schema in ['qas30_ai_selection_request', 'qas30_ai_selection_decision', 'qas30_ai_selection_receipt', 'live_batch', 'batch_submit_receipt', 'qas30_observation']:
    save(WORKSPACE / '05_code/source/packages/contracts/schemas' / (schema+'.schema.json'),
         HERE / 'qf_algorithm/schemas' / (schema+'.schema.json'))

def test_imports(text):
    for name in MODULES + ['local_noise']:
        text = re.sub(r'(?m)^(\s*)from ' + name + r' import ', r'\1from qf_algorithm.legacy.' + name + ' import ', text)
        text = re.sub(r'(?m)^(\s*)import ' + name + r' as (\w+)', r'\1from qf_algorithm.legacy import ' + name + r' as \2', text)
        text = text.replace("patch('" + name + '.', "patch('qf_algorithm.legacy." + name + '.')
        text = text.replace('patch("' + name + '.', 'patch("qf_algorithm.legacy.' + name + '.')
    return text.replace('from qf_quantum_worker', 'from qf_algorithm.legacy.quantum_worker')

for name in ['test_research_core', 'test_quantum_search', 'test_stock_models']:
    save(SOURCES / (name+'.py'), HERE.parent / 'tests' / (name+'.py'), test_imports)
save(WORKSPACE / '05_code/source/tests/python/test_qas30_tianyan.py', HERE.parent / 'tests/test_qas30_tianyan.py', test_imports)

old = WORKSPACE / '05_code/software_delivery/software'
def shared_tests(text):
    text = text.replace('ROOT=Path(__file__).resolve().parents[1]\nsys.path.insert(0,str(ROOT))',
                        'from qf_algorithm.paths import DataLayout\nROOT=DataLayout.resolve().root')
    text = text.replace('str(ROOT/"qf_reproduce.py")', '"-m","qf_algorithm.compat_cli"')
    text = text.replace('output_dir=ROOT/"data"', 'output_dir=DataLayout.resolve().campaign')
    return text
save(old / 'tests/test_shared_interface.py', HERE.parent / 'tests/test_shared_interface.py', shared_tests)
def api_adapter(text):
    start = text.index('ROOT = Path(')
    end = text.index('import numpy as np')
    text = text[:start] + 'from .paths import DataLayout, PACKAGE\nROOT = PACKAGE.parent\nALGORITHMS = PACKAGE / "legacy"\n\n' + text[end:]
    for name in MODULES:
        text = text.replace('from ' + name + ' import ', 'from .legacy.' + name + ' import ')
    text = text.replace('"software_version": "1.0.0"', '"software_version": "2.0.0"')
    text = text.replace('if any(v is None for v in runtime["packages"].values()):', 'if any(runtime["packages"][k] is None for k in ["numpy", "pandas", "scipy", "scikit-learn", "cqlib", "matplotlib"]):')
    text = text.replace('self.data = Path(data_root).resolve()\n        self.campaign = self.data / "campaign"',
                        'self.layout = DataLayout.resolve(data_root)\n        self.data = self.layout.root\n        self.campaign = self.layout.campaign')
    text = text.replace('not path.is_relative_to(ROOT / "03_data")', 'not path.is_relative_to(self.layout.d02)')
    text = text.replace('ROOT / "03_data/ready/d02/core6_model_inputs"', 'ctx.layout.d02')
    text = text.replace('ctx.data / "coverage_manifest.json"', 'ctx.layout.coverage')
    text = text.replace('ctx.data / "experiment_registry.json"', 'ctx.layout.registry')
    text = text.replace('ctx.data / "hardware_matched/hardware_local_comparison/analysis.json"', 'ctx.layout.hardware / "hardware_local_comparison/analysis.json"')
    text = text.replace('Path(data_root or ROOT / "data").resolve()', 'DataLayout.resolve(data_root).root')
    text = text.replace('Path(output_dir or ROOT / "outputs")', 'Path(output_dir or Path.cwd() / "outputs")')
    text = text.replace('if destination.is_relative_to(data) or destination.is_relative_to(ROOT / "03_data") or destination.is_relative_to(ALGORITHMS):',
                        'if DataLayout.resolve(data).protected(destination):')
    text = text.replace('load_json(ROOT / "provenance/delivery_baseline.json")', 'load_json(PACKAGE / "provenance/delivery_baseline.json")')
    text = text.replace('digest(data / "coverage_manifest.json")', 'digest(ctx.layout.coverage)')
    text = text.replace('load_json(data / "coverage_manifest.json")', 'load_json(ctx.layout.coverage)')
    text = text.replace('p = data / "campaign" / row["path"]', 'p = ctx.campaign / row["path"]')
    text = text.replace('p.resolve().is_relative_to(data / "campaign")', 'p.resolve().is_relative_to(ctx.campaign)')
    return text
save(old / 'qf_algorithm/api.py', HERE / 'qf_algorithm/api.py', api_adapter)

def recompute_adapter(text):
    text = text.replace('from .api import ROOT, ALGORITHMS, digest, identity, load_json, write_json',
                        'from .api import ROOT, ALGORITHMS, digest, identity, load_json, write_json\nfrom .paths import DataLayout, PACKAGE')
    text = text.replace('prefix = "/home/admin/.local/share/qf-remote-experiments/campaigns/e01_e07_remote_20260907T160709Z"',
                        'marker = "/campaigns/e01_e07_remote_20260907T160709Z"\n    prefix = value.split(marker)[0] + marker if isinstance(value, str) and marker in value else "\\0"')
    text = text.replace('campaign = data / "campaign"', 'layout = DataLayout.resolve(data)\n    campaign = layout.campaign')
    text = text.replace('[sys.executable, "-B", str(ALGORITHMS / script),', '[sys.executable, "-B", "-m", "qf_algorithm.legacy." + Path(script).stem,')
    text = text.replace('ROOT / "03_data/ready/d02/core6_model_inputs"', 'layout.d02')
    text = text.replace('data / "campaign_configuration.json"', 'layout.configuration')
    text = text.replace('        freeze.update(data_epoch=epoch, parent_freeze_sha256=digest(original), software_run_id=run_id)',
                        '        freeze.update(data_epoch=epoch, parent_freeze_sha256=digest(original), software_run_id=run_id)\n        freeze["parent_implementation"] = freeze["implementation"]\n        freeze["implementation"] = [{"name": p["name"], "sha256": digest(ALGORITHMS / p["name"])} for p in freeze["implementation"]]')
    text = text.replace('load_json(ROOT / "provenance/delivery_baseline.json")', 'load_json(PACKAGE / "provenance/delivery_baseline.json")')
    text = text.replace('Path(data_root or ROOT / "data").resolve()', 'DataLayout.resolve(data_root).root')
    text = text.replace('Path(output_dir or ROOT / "outputs")', 'Path(output_dir or Path.cwd() / "outputs")')
    text = text.replace('if out.is_relative_to(data) or out.is_relative_to(ROOT / "03_data") or out.is_relative_to(ALGORITHMS):', 'if DataLayout.resolve(data).protected(out):')
    text = re.sub(r'(?m)^    env\["PYTHONPATH"\].*$', '    env["QF_DATA_ROOT"] = str(data)', text)
    text = text.replace('cwd=ROOT, env=env', 'cwd=out, env=env')
    text = text.replace('        freeze.update(campaign_id=run_id, data_epoch=epoch, parent_freeze_sha256=digest(original))',
                        '        freeze.update(campaign_id=run_id, data_epoch=epoch, parent_freeze_sha256=digest(original))\n        freeze["parent_implementation"] = freeze["implementation"]\n        freeze["implementation"] = [{"path": str(p), "sha256": digest(p)} for p in ALGORITHMS.glob("*.py")]')
    return text
save(old / 'qf_algorithm/recompute.py', HERE / 'qf_algorithm/recompute.py', recompute_adapter)
save(old / 'qf_reproduce.py', HERE / 'qf_algorithm/compat_cli.py')
for name in ['requirements.lock', 'requirements.in', 'THIRD_PARTY_NOTICES.md', 'DATA_NOTICE.md', 'COMPETITION_EVALUATION_NOTICE.md']:
    if name.startswith('requirements.'):
        extra = HERE / 'configs' / ('acceptance-build-tools.' + name.rsplit('.', 1)[1])
        save(old / name, HERE / name, lambda text: text + '\n# Software 2.0.0 installation and acceptance build tools\n' + extra.read_text())
        records[-1]['transform'] = 'APPEND_HASH_LOCKED_PIP_BUILD_TOOLS_PRESERVING_ORIGINAL_DEPENDENCY_BYTES'
        records[-1]['additional_parents'] = [{'path': extra.relative_to(WORKSPACE).as_posix(), 'delivery_path': 'software/'+extra.relative_to(HERE).as_posix(), 'sha256': sha(extra.read_bytes()), 'bytes': extra.stat().st_size}]
    else:
        save(old / name, HERE / name)
commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=WORKSPACE, text=True).strip()
provenance = HERE / 'qf_algorithm/provenance'
provenance.mkdir(exist_ok=True)
(provenance / 'delivery_baseline.json').write_text(json.dumps({'workspaceCommit': commit, 'version': '2.0.0'}, indent=2) + '\n')
(HERE / 'provenance').mkdir(exist_ok=True)
for source, target, description in [(SOURCES / 'stock_finance.py', HERE / 'qf_algorithm/risk.py', 'EXTRACT_RISK_HEAD_FORMULA_TO_VALIDATED_PUBLIC_ARRAY_INTERFACE'),
                                     (WORKSPACE / '05_code/source/reference/control-plane/qas30-ai-selector.ts', HERE / 'qf_algorithm/selection.py', 'PYTHON_FINITE_BUNDLE_VALIDATION_AND_PUBLIC_RIDGE_PROXY_ADAPTER')]:
    records.append({'source_repository': WORKSPACE.name, 'source_path': source.relative_to(WORKSPACE).as_posix(),
                    'source_sha256': sha(source.read_bytes()), 'source_bytes': source.stat().st_size,
                    'target_path': target.relative_to(HERE).as_posix(), 'target_sha256': sha(target.read_bytes()), 'target_bytes': target.stat().st_size,
                    'transform': description, 'evidence_role': 'DERIVED_PUBLIC_ALGORITHM_INTERFACE', 'license': 'TEAM_SOURCE_REVIEW_DISTRIBUTION',
                    'redaction_status': 'NO_CREDENTIAL_OR_PERSONAL_FORM_INPUT'})
for record in records:
    target = (HERE / record['target_path']).resolve()
    record['delivery_source_path'] = record['source_path']
    record['delivery_target_path'] = ('software/' + target.relative_to(HERE).as_posix()
                                      if target.is_relative_to(HERE) else target.relative_to(WORKSPACE).as_posix())
(HERE / 'provenance/imports.json').write_text(json.dumps({'schemaVersion': 'qf.software-imports.v2', 'workspaceCommit': commit, 'records': records}, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'imported_files': len(records), 'workspaceCommit': commit}))
