import os,json,uuid
from pathlib import Path
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.silver_quality import assess_registered_silver
from dataris.acceptance import evaluate_silver_acceptance
root=Path(os.environ['DATARIS_R03A1_LOCAL']); engine=create_engine(os.environ['DATARIS_TEST_DSN']); ar=AssetRegistry(); storage=json.loads((root/'registration.json').read_text())['storage_ids']; silver=json.loads((root/'silver-result.json').read_text()); output_id=uuid.UUID(str(silver['output_asset_id'])); execution_id=uuid.UUID(str(silver['execution_id']))
quality=assess_registered_silver(ar,engine.connect,asset_id=output_id,evidence_storage_id=uuid.UUID(storage['evidence']),configuration=json.loads((Path.cwd()/'config/demonstrations/m13c/silver-quality-global.json').read_text()))
(root/'silver-quality.json').write_text(json.dumps(quality,default=str,indent=2)); print(json.dumps({'stage':'silver_quality','evidence_asset_id':quality['assessment_asset_id'],'result':quality['result']}))
policy=json.loads((Path.cwd()/'config/demonstrations/m13c/silver-acceptance-global.json').read_text()); decision=evaluate_silver_acceptance(ar,engine.connect,asset_id=output_id,execution_id=execution_id,quality_evidence_id=uuid.UUID(quality['assessment_asset_id']),policy=policy)
(root/'silver-acceptance.json').write_text(json.dumps(decision,default=str,indent=2)); print(json.dumps({'stage':'silver_acceptance','decision':decision['decision'],'acceptance_id':decision['acceptance_id'],'reason':decision['reason']}))
