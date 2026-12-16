import os
from pathlib import Path
from sqlalchemy import create_engine
from dataris.migrations import upgrade

dsn = os.environ['DATARIS_TEST_DSN']
engine = create_engine(dsn)
upgrade(engine)
print('migration complete')
