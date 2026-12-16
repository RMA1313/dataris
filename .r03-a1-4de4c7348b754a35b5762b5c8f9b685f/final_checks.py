import os,json,uuid,hashlib,sys
from pathlib import Path
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.storage_backends import S3StorageBackend
from dataris.acceptance import get_acceptance_decision
from dataris.registry import processing_executions
from sqlalchemy import select
root=Path(os.environ['DATARIS_R03A1_LOCAL']); data=json.loads((root/'registration.json').read_text()); engine=create_engine(os.environ['DATARIS_TEST_DSN']); ar=AssetRegistry(); gold=json.loads((root/'gold-result.json').read_text()); original=bytes.fromhex('deadbeef')
with engine.connect() as c:
 asset=ar.get_asset(c,uuid.UUID(gold['asset_id'])); location=next(x for x in ar.list_locations(c,asset.id) if x.storage_id==uuid.UUID(data['storage_ids']['s3_output'])); backend=S3StorageBackend(ar.get_storage_root(c,location.storage_id)); before=backend.inspect(location.relative_path)
try:
 backend.write_staged(location.relative_path,__import__('io').BytesIO(original),max_bytes=100,expected_sha256=hashlib.sha256(original).hexdigest()); conflict='FAILED_OVERWRITE_ACCEPTED'
except Exception as error: conflict='rejected:'+type(error).__name__
after=backend.inspect(location.relative_path); assert (before.observed_sha256,before.observed_byte_size)==(after.observed_sha256,after.observed_byte_size)==(asset.integrity['observed_sha256'],asset.byte_size)
with engine.connect() as c:
 rows=c.execute(select(processing_executions).order_by(processing_executions.c.started_at)).mappings().all(); executions=[{'execution_id':str(r['id']),'asset_id':str(r['asset_id']),'status':r['status'],'stage_outcomes':r['stage_outcomes'],'result':r['result'],'evidence_refs':r['evidence_refs']} for r in rows]
(root/'execution-ledger.json').write_text(json.dumps(executions,default=str,indent=2)); print(json.dumps({'conflict_write':conflict,'after_sha256':after.observed_sha256,'after_size':after.observed_byte_size,'gold_sha256':asset.integrity['observed_sha256'],'gold_size':asset.byte_size,'executions':len(executions)}))
