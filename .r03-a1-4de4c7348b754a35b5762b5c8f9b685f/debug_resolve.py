import os,json,uuid
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.storage_backends import open_registered_asset
from dataris.local_storage import StorageAccessError
root=json.load(open(os.path.join(os.environ['DATARIS_R03A1_LOCAL'],'registration.json'))); e=create_engine(os.environ['DATARIS_TEST_DSN']); a=AssetRegistry()
with e.connect() as c:
 x=a.get_storage_root(c,uuid.UUID(root['storage_ids']['s3'])); print(json.dumps({'root':x.configuration,'asset':str(root['asset_id'])}))
try:
 r=open_registered_asset(a,e.connect,asset_id=uuid.UUID(root['asset_id'])); print(r.backend.inspect(r.location.relative_path))
except Exception as error: print(type(error).__name__,repr(error.__cause__),repr(getattr(error,'errno',None)))
