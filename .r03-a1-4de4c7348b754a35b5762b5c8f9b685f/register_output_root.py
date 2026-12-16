import os,json,uuid
from pathlib import Path
from sqlalchemy import create_engine
from dataris.asset_registry import AssetRegistry
root=Path(os.environ['DATARIS_R03A1_LOCAL']); path=root/'registration.json'; data=json.loads(path.read_text()); engine=create_engine(os.environ['DATARIS_TEST_DSN']); i=uuid.uuid4(); bucket=os.environ['DATARIS_R03A1_BUCKET']; document={'contract_version':'1.0','storage_id':str(i),'type':'object_storage','role':'derived_outputs','root':{'uri':f's3://{bucket}','bucket':bucket,'region':'us-east-1','endpoint_url':os.environ['DATARIS_R03A1_ENDPOINT'],'access_key_environment_variable':'DATARIS_R03A1_ACCESS','secret_key_environment_variable':'DATARIS_R03A1_SECRET','prefix':'r03-a1'},'access':{'read':'allowed','write':'allowed'},'capacity':{'minimum_free_bytes':0},'availability':'required','access_boundary_ref':'urn:dataris:r03-a1:owned-output'}
with engine.begin() as c: AssetRegistry().register_storage_root(c,document)
data['storage_ids']['s3_output']=str(i);path.write_text(json.dumps(data,indent=2));print(json.dumps({'s3_output_storage_id':str(i)}))
