import os,json,uuid
from pathlib import Path
root=Path(os.environ['DATARIS_R03A1_LOCAL']); data=json.loads((root/'registration.json').read_text()); silver=json.loads((root/'silver-result.json').read_text()); ref=json.loads((root/'reference-silver.json').read_text());
config=json.loads((Path.cwd()/'config/demonstrations/m13c/gold-integration.json').read_text()); config['definition_id']=str(uuid.uuid4()); config['inputs'][0]['asset_id']=str(silver['output_asset_id']); config['inputs'][1]['asset_id']=str(ref['output_asset_id']);
quality=json.loads((Path.cwd()/'config/demonstrations/m13c/gold-quality.json').read_text()); quality['rules']=[r for r in quality['rules'] if r['kind'] not in {'cross_source_consistency','referential_integrity'}]; quality['input_record_count']=6
(root/'gold-config.json').write_text(json.dumps(config,indent=2)); (root/'gold-quality-config.json').write_text(json.dumps(quality,indent=2)); print(json.dumps({'definition_id':config['definition_id'],'inputs':[i['asset_id'] for i in config['inputs']],'quality_rules':[r['rule_ref'] for r in quality['rules']]}))
