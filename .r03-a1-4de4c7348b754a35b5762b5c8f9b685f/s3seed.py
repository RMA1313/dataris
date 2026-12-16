import os,json,hashlib,time,uuid
from pathlib import Path
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
root=Path(os.environ['DATARIS_R03A1_LOCAL']); endpoint=os.environ['DATARIS_R03A1_ENDPOINT']; bucket=os.environ['DATARIS_R03A1_BUCKET']; access=os.environ['DATARIS_R03A1_ACCESS']; secret=os.environ['DATARIS_R03A1_SECRET']
s3=boto3.client('s3',endpoint_url=endpoint,region_name='us-east-1',aws_access_key_id=access,aws_secret_access_key=secret,config=Config(s3={'addressing_style':'path'},retries={'total_max_attempts':1}))
for attempt in range(60):
 try: s3.create_bucket(Bucket=bucket); break
 except ClientError as error:
  if error.response.get('Error',{}).get('Code') in ('BucketAlreadyOwnedByYou',): break
  if attempt==59: raise
  time.sleep(1)
(root/'source.csv').write_bytes(b'year,value\n2022,0.100\n2023,0.200\n2024,0.300\n')
s3.put_object(Bucket=bucket,Key='input/source.csv',Body=(root/'source.csv').read_bytes())
print(json.dumps({'bucket':bucket,'input_key':'input/source.csv','sha256':hashlib.sha256((root/'source.csv').read_bytes()).hexdigest(),'size':(root/'source.csv').stat().st_size,'endpoint':endpoint}))
