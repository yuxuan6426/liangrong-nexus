"""Validate primary matched-reference artifacts and CSV at rest, offline."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,csv,hashlib,json
import jsonschema
from hardware_matched_analysis import counts_vector

ROOT=Path(__file__).resolve().parents[3]
SHA={'type':'string','pattern':'^[a-f0-9]{64}$'}
PROBS={'type':'array','minItems':64,'maxItems':64,'items':{'type':'number','minimum':0,'maximum':1}}
COUNTS={'type':'object','minProperties':1,'propertyNames':{'pattern':'^[01]{6}$'},
        'additionalProperties':{'type':'integer','minimum':0,'maximum':1024}}
COMMON={'type':'object','required':['schema_version','experiment_id','run_id','data_epoch'],
        'properties':{'schema_version':{'type':'string'},'experiment_id':{'const':'E07'},
                      'run_id':{'type':'string','minLength':1},'data_epoch':{'type':'string','minLength':1}}}
SCHEMAS={
 'input':{'allOf':[COMMON,{'type':'object','required':['canonical_qcis_sha256','hardware_query_id','hardware_result_sha256','cached_ideal_probabilities','qcis_no_terminal_newline','finite_shots'],
  'properties':{'canonical_qcis_sha256':SHA,'hardware_result_sha256':SHA,'cached_ideal_probabilities':PROBS,'finite_shots':{'const':1024},
  'hardware_query_id':{'type':'string','pattern':'^[0-9]+$'},'qcis_no_terminal_newline':{'type':'string','minLength':1}}}]},
 'result':{'allOf':[COMMON,{'type':'object','required':['state','ideal_probabilities','noisy_probabilities','finite_shot_counts','finite_shots','input_sha256','manifest_sha256','implementation_sha256','density_diagnostics'],
  'properties':{'state':{'const':'COMPLETED'},'ideal_probabilities':PROBS,'noisy_probabilities':PROBS,'finite_shot_counts':COUNTS,
    'finite_shots':{'const':1024},'input_sha256':SHA,'manifest_sha256':SHA,'implementation_sha256':SHA,
    'density_diagnostics':{'type':'object','required':['hermiticity_error','minimum_eigenvalue','trace_error'],
        'properties':{'hermiticity_error':{'type':'number','maximum':1e-9},'trace_error':{'type':'number','maximum':1e-9},
                      'minimum_eigenvalue':{'type':'number','minimum':-1e-9}}}}}]},
 'manifest':{'allOf':[COMMON,{'type':'object','required':['input_count','inputs','noise_model','implementation'],
  'properties':{'input_count':{'const':1000},'inputs':{'type':'array','minItems':1000,'maxItems':1000,'items':{'type':'object','required':['circuit_id','path','sha256'],'properties':{'sha256':SHA}}},
  'implementation':{'type':'object','required':['path','sha256'],'properties':{'sha256':SHA}}}}]},
 'summary':{'allOf':[COMMON,{'type':'object','required':['state','circuit_count','finite_shot_count','results','maximum_ideal_equivalence_total_variation'],
  'properties':{'state':{'const':'COMPLETED'},'circuit_count':{'const':1000},'finite_shot_count':{'const':1024000},
  'results':{'type':'array','minItems':1000,'maxItems':1000},
  'maximum_ideal_equivalence_total_variation':{'type':'number','minimum':0,'maximum':1e-9}}}]},
 'analysis':{'type':'object','required':['state','scope','circuit_count','records','family_results','statistics','analysis_plan_sha256','manifest_sha256'],
  'properties':{'state':{'const':'COMPLETED'},'circuit_count':{'const':1000},'analysis_plan_sha256':SHA,'manifest_sha256':SHA,
  'records':{'type':'array','minItems':1000,'maxItems':1000,'items':{'type':'object','required':['circuit_id','hardware_query_id','input_sha256','local_result_sha256','hardware_result_sha256','hardware_vs_ideal_tv','hardware_vs_local_noise_tv'],
   'properties':{'hardware_vs_ideal_tv':{'type':'number','minimum':0,'maximum':1},'hardware_vs_local_noise_tv':{'type':'number','minimum':0,'maximum':1}}}}}}
}

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text())
def main(run, output):
 ref=run/'local_reference';m=read(ref/'manifest.json');summary=read(ref/'summary.json')
 checks=0
 def validate(obj,kind):
  nonlocal checks
  jsonschema.Draft202012Validator(SCHEMAS[kind]).validate(obj);checks+=1
 validate(m,'manifest');validate(summary,'summary')
 for row in m['inputs']:
  ip=ref/row['path'];x=read(ip);assert digest(ip)==row['sha256'];validate(x,'input')
  r=read(ref/'results'/(row['circuit_id']+'.json'));validate(r,'result')
  assert r['input_sha256']==row['sha256'];counts_vector(r['finite_shot_counts'])
  assert abs(sum(r['ideal_probabilities'])-1)<1e-9 and abs(sum(r['noisy_probabilities'])-1)<1e-9
 analyses=[]
 for directory in ['hardware_local_comparison','hardware_cloud_comparison']:
  ap=run/directory/'analysis.json'
  if not ap.exists():continue
  a=read(ap);validate(a,'analysis')
  assert a['manifest_sha256']==digest(ref/'manifest.json') and a['analysis_plan_sha256']==digest(run/'analysis_plan.json')
  with (ap.parent/'per_circuit.csv').open() as f:rows=list(csv.DictReader(f))
  assert len(rows)==len({r['circuit_id'] for r in rows})==1000
  assert [r['circuit_id'] for r in rows]==[r['circuit_id'] for r in a['records']]
  for r,j in zip(rows,a['records']):
   for k,v in j.items():
    if isinstance(v,(int,float)):assert abs(float(r[k])-v)<1e-12
    else:assert r[k]==str(v)
  analyses.append({'path':str(ap.relative_to(ROOT)),'sha256':digest(ap)})
 output.mkdir(exist_ok=False,parents=True)
 (output/'schemas.json').write_text(json.dumps({'$schema':'https://json-schema.org/draft/2020-12/schema','$defs':SCHEMAS},indent=2)+'\n')
 result={'status':'PASS','checked_at':datetime.now(timezone.utc).isoformat(),'schema_checks':checks,'unique_circuits':1000,'local_shots':1024000,
 'csv_rows_per_analysis':1000,'probability_conservation':'PASS','density_diagnostics':'PASS',
 'manifest_sha256':digest(ref/'manifest.json'),'summary_sha256':digest(ref/'summary.json'),
 'schemas_sha256':digest(output/'schemas.json'),'validation_code_sha256':digest(Path(__file__)),'analyses':analyses,'network_calls':0}
 (output/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
 a=p.parse_args();main(a.run.resolve(),a.output.resolve())

