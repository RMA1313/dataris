import os,json,hashlib,uuid
from pathlib import Path
from datetime import UTC,datetime
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
from dataris.local_storage import inspect_file
from dataris.storage_backends import S3StorageBackend
from dataris.registry import Registry
root=Path(os.environ['DATARIS_R03A1_LOCAL']); data=json.loads((root/'registration.json').read_text()); engine=create_engine(os.environ['DATARIS_TEST_DSN']); ar=AssetRegistry(); reg=Registry(); csv=b'year,value\n2022,0.110\n2023,0.210\n2024,0.290\n'; source=root/'reference.csv';source.write_bytes(csv); dsid=uuid.uuid4(); assetid=uuid.uuid4(); s3id=uuid.UUID(data['storage_ids']['s3']);
with engine.begin() as c: reg.register(c,'dataset',{'contract_version':'1.0','id':str(dsid),'kind':'dataset','name':'Owned synthetic reference series','description':'Synthetic related series for Gold integration'})
with engine.connect() as c: backend=S3StorageBackend(ar.get_storage_root(c,s3id))
backend.client.put_object(Bucket=backend.bucket,Key=backend.key('input/reference.csv'),Body=csv); observed=backend.inspect('input/reference.csv'); now=datetime.now(UTC).isoformat(); doc={'contract_version':'1.0','asset_id':str(assetid),'dataset_ref':str(dsid),'role':'original','original_filename':'reference.csv','media_type':'text/csv','byte_size':observed.observed_byte_size,'integrity':{'status':'verified','verification_scope':'full_content','observed_sha256':observed.observed_sha256,'observed_byte_size':observed.observed_byte_size,'verified_at':now,'verification_evidence_ref':'urn:dataris:r03-a1:reference-integrity'},'provenance_refs':['urn:dataris:r03-a1:owned-synthetic-reference'],'relationships':[],'state':'finalized'}; lid=uuid.uuid4(); loc={'contract_version':'1.0','location_id':str(lid),'asset_ref':str(assetid),'storage_ref':str(s3id),'relative_path':'input/reference.csv','availability':'available','integrity_status':'verified','verification':{'observed_sha256':observed.observed_sha256,'observed_byte_size':observed.observed_byte_size,'verified_at':now,'evidence_ref':'urn:dataris:r03-a1:reference-integrity'}}
with engine.begin() as c: ar.register_asset(c,doc); ar.register_location(c,loc)
data['reference_asset_id']=str(assetid);data['reference_dataset_id']=str(dsid);data['reference_sha256']=observed.observed_sha256;data['reference_byte_size']=observed.observed_byte_size;(root/'registration.json').write_text(json.dumps(data,indent=2));print(json.dumps({'reference_asset_id':str(assetid),'sha256':observed.observed_sha256,'byte_size':observed.observed_byte_size}))
