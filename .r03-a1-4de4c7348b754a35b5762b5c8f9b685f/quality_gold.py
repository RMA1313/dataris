import os,json,hashlib,uuid
from pathlib import Path
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.gold_quality import assess_registered_gold
from dataris.acceptance import evaluate_silver_acceptance
from dataris.storage_backends import S3StorageBackend
from dataris.local_storage import StorageAccessError
root=Path(os.environ['DATARIS_R03A1_LOCAL']); data=json.loads((root/'registration.json').read_text()); engine=create_engine(os.environ['DATARIS_TEST_DSN']); ar=AssetRegistry(); config=json.loads((root/'gold-config.json').read_text()); qconfig=json.loads((root/'gold-quality-config.json').read_text()); qsha=hashlib.sha256(json.dumps(config,sort_keys=True,separators=(',',':')).encode()).hexdigest(); gold=json.loads((root/'gold-result.json').read_text());
quality=assess_registered_gold(ar,engine.connect,asset_id=uuid.UUID(gold['asset_id']),evidence_storage_id=uuid.UUID(data['storage_ids']['evidence']),configuration=qconfig,integration_execution_id=uuid.UUID(gold['execution_id']),integration_configuration_sha256=qsha); (root/'gold-quality.json').write_text(json.dumps(quality,default=str,indent=2)); print(json.dumps({'stage':'gold_quality','evidence_asset_id':quality['assessment_asset_id'],'result':quality['result'],'checks':[(a['rule_ref'],a['result'],a['execution']) for a in quality['assessments']]}))
policy=json.loads((Path.cwd()/'config/demonstrations/m13c/gold-acceptance.json').read_text()); policy['required_quality_rules']=[r['rule_ref'] for r in qconfig['rules']]; decision=evaluate_silver_acceptance(ar,engine.connect,asset_id=uuid.UUID(gold['asset_id']),execution_id=uuid.UUID(gold['execution_id']),quality_evidence_id=uuid.UUID(quality['assessment_asset_id']),policy=policy); (root/'gold-acceptance.json').write_text(json.dumps(decision,default=str,indent=2)); print(json.dumps({'stage':'gold_acceptance','decision':decision['decision'],'acceptance_id':decision['acceptance_id'],'reason':decision['reason']}))
with engine.connect() as c:
 asset=ar.get_asset(c,uuid.UUID(gold['asset_id'])); locations=ar.list_locations(c,asset.id); location=next(x for x in locations if x.storage_id==uuid.UUID(data['storage_ids']['s3_output'])); backend=S3StorageBackend(ar.get_storage_root(c,location.storage_id)); observed=backend.inspect(location.relative_path)
print(json.dumps({'remote_key':backend.key(location.relative_path),'sha256':observed.observed_sha256,'size':observed.observed_byte_size,'registered_sha256':asset.integrity['observed_sha256'],'registered_size':asset.byte_size}))
