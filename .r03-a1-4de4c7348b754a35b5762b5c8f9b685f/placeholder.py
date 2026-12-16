import os,time,boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from pathlib import Path
root=Path(os.environ['DATARIS_VERIFY_RUN_ID'])
