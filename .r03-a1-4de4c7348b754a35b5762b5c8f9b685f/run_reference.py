import os,json,uuid
from pathlib import Path
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.bronze_operations import execute_registered_asset
from dataris.silver import execute_silver
from dataris.silver_quality import assess_registered_silver
from dataris.acceptance import evaluate_silver_acceptance
root=Path(os.environ['DATARIS_R03A1_LOCAL']); data=json.loads((root/'registration.json').read_text()); engine=create_engine(os.environ['DATARIS_TEST_DSN']); ar=AssetRegistry(); evidence=uuid.UUID(data['storage_ids']['evidence']); silverroot=uuid.UUID(data['storage_ids']['silver']); asset=uuid.UUID(data['reference_asset_id'])
bronze=execute_registered_asset(ar,engine.connect,asset_id=asset,evidence_storage_id=evidence,configuration=json.loads((Path.cwd()/'config/demonstrations/m13c/bronze.json').read_text())); (root/'reference-bronze.json').write_text(json.dumps(bronze,default=str,indent=2)); print(json.dumps({'stage':'reference_bronze','execution_id':str(bronze['execution_id']),'status':bronze['status']}))
silver=execute_silver(ar,engine.connect,asset_id=asset,output_storage_id=silverroot,configuration=json.loads((Path.cwd()/'config/demonstrations/m13c/silver-reference.json').read_text())); (root/'reference-silver.json').write_text(json.dumps(silver,default=str,indent=2)); print(json.dumps({'stage':'reference_silver','execution_id':str(silver['execution_id']),'asset_id':str(silver['output_asset_id']),'status':silver['status']}))
quality=assess_registered_silver(ar,engine.connect,asset_id=uuid.UUID(str(silver['output_asset_id'])),evidence_storage_id=evidence,configuration=json.loads((Path.cwd()/'config/demonstrations/m13c/silver-quality-reference.json').read_text())); (root/'reference-quality.json').write_text(json.dumps(quality,default=str,indent=2)); print(json.dumps({'stage':'reference_quality','asset_id':quality['assessment_asset_id'],'result':quality['result']}))
decision=evaluate_silver_acceptance(ar,engine.connect,asset_id=uuid.UUID(str(silver['output_asset_id'])),execution_id=uuid.UUID(str(silver['execution_id'])),quality_evidence_id=uuid.UUID(quality['assessment_asset_id']),policy=json.loads((Path.cwd()/'config/demonstrations/m13c/silver-acceptance-reference.json').read_text())); (root/'reference-acceptance.json').write_text(json.dumps(decision,default=str,indent=2)); print(json.dumps({'stage':'reference_acceptance','decision':decision['decision'],'acceptance_id':decision['acceptance_id'],'reason':decision['reason']}))
