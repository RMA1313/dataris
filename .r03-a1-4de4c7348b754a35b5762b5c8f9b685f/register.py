import os,json,hashlib,uuid,sys
from pathlib import Path
from datetime import UTC,datetime
from sqlalchemy import create_engine
sys.path.insert(0,str(Path.cwd()/'src'))
from dataris.registry import Registry
from dataris.asset_registry import AssetRegistry
from dataris.local_storage import inspect_file
from dataris.storage_backends import S3StorageBackend
from dataris.validation import SchemaRegistry
root=Path(os.environ['DATARIS_R03A1_LOCAL']); db=create_engine(os.environ['DATARIS_TEST_DSN']); reg=Registry(); ar=AssetRegistry(); s3id=uuid.uuid4(); evidenceid=uuid.uuid4(); silverid=uuid.uuid4(); datasetid=uuid.uuid4(); pubid=uuid.uuid4(); sourceid=uuid.uuid4(); assetid=uuid.uuid4(); endpoint=os.environ['DATARIS_R03A1_ENDPOINT']; bucket=os.environ['DATARIS_R03A1_BUCKET']
def storage(i,kind,role,uri,access,extra=None):
 return {'contract_version':'1.0','storage_id':str(i),'type':kind,'role':role,'root':{'uri':uri,**(extra or {})},'access':access,'capacity':{'minimum_free_bytes':0},'availability':'required','access_boundary_ref':'urn:dataris:r03-a1:owned-verification'}
s3doc=storage(s3id,'object_storage','preserved_data',f's3://{bucket}',{'read':'allowed','write':'allowed'},{'bucket':bucket,'region':'us-east-1','endpoint_url':endpoint,'access_key_environment_variable':'DATARIS_R03A1_ACCESS','secret_key_environment_variable':'DATARIS_R03A1_SECRET','prefix':'r03-a1'})
evdoc=storage(evidenceid,'local_filesystem','derived_outputs',str(root/'evidence'),{'read':'allowed','write':'allowed'})
sildoc=storage(silverid,'local_filesystem','derived_outputs',str(root/'silver'),{'read':'allowed','write':'allowed'})
for d in (s3doc,evdoc,sildoc): SchemaRegistry().validate('https://dataris.invalid/schemas/storage.schema.json',d)
with db.begin() as c:
 for d in (s3doc,evdoc,sildoc): ar.register_storage_root(c,d)
 for kind,i,name,desc in [('publisher',pubid,'Dataris synthetic pipeline owner','Owned test fixture'),('dataset',datasetid,'Owned synthetic annual series','Three synthetic annual values'),('source',sourceid,'RustFS synthetic CSV','Owned synthetic CSV object')]:
  doc={'contract_version':'1.0','id':str(i),'kind':kind,'name':name}
  if kind=='source': doc.update({'description':desc,'access_locations':[f's3://{bucket}/input/source.csv'],'access_method':'direct_http','datasets':[{'id':str(datasetid)}],'refresh':{'policy':'manual'},'acquisition_strategy':'snapshot','enabled':False})
  elif kind=='publisher': doc['description']=desc
  reg.register(c,kind,doc)
source_bytes=(root/'source.csv').read_bytes(); inspection=inspect_file(root/'source.csv'); backend=S3StorageBackend(ar.get_storage_root(db.connect(),s3id))
remote=backend.inspect('input/source.csv')
assert remote.observed_sha256==inspection.observed_sha256 and remote.observed_byte_size==inspection.observed_byte_size
now=datetime.now(UTC).isoformat(); aidoc={'contract_version':'1.0','asset_id':str(assetid),'dataset_ref':str(datasetid),'role':'original','original_filename':'source.csv','media_type':'text/csv','byte_size':remote.observed_byte_size,'integrity':{'status':'verified','verification_scope':'full_content','observed_sha256':remote.observed_sha256,'observed_byte_size':remote.observed_byte_size,'verified_at':now,'verification_evidence_ref':'urn:dataris:r03-a1:source-verification'},'provenance_refs':['urn:dataris:r03-a1:owned-synthetic-input'],'relationships':[],'state':'finalized'}; lid=uuid.uuid4(); loc={'contract_version':'1.0','location_id':str(lid),'asset_ref':str(assetid),'storage_ref':str(s3id),'relative_path':'input/source.csv','availability':'available','integrity_status':'verified','verification':{'observed_sha256':remote.observed_sha256,'observed_byte_size':remote.observed_byte_size,'verified_at':now,'evidence_ref':'urn:dataris:r03-a1:source-verification'}}
with db.begin() as c: ar.register_asset(c,aidoc); ar.register_location(c,loc)
print(json.dumps({'storage_ids':{'s3':str(s3id),'evidence':str(evidenceid),'silver':str(silverid)},'dataset_id':str(datasetid),'asset_id':str(assetid),'location_id':str(lid),'sha256':remote.observed_sha256,'byte_size':remote.observed_byte_size},indent=2))
for p in (root/'evidence',root/'silver',root/'tmp'): p.mkdir(exist_ok=True)
