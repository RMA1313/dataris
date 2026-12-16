import os,boto3
from botocore.config import Config
from pathlib import Path
client=boto3.client('s3',endpoint_url=os.environ['DATARIS_R03A1_ENDPOINT'],region_name='us-east-1',aws_access_key_id=os.environ['DATARIS_R03A1_ACCESS'],aws_secret_access_key=os.environ['DATARIS_R03A1_SECRET'],config=Config(s3={'addressing_style':'path'}))
client.put_object(Bucket=os.environ['DATARIS_R03A1_BUCKET'],Key='r03-a1/input/source.csv',Body=(Path(os.environ['DATARIS_R03A1_LOCAL'])/'source.csv').read_bytes())
print('registered-prefix-key-created')
