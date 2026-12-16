import os
from sqlalchemy import create_engine, text
engine=create_engine(os.environ['DATARIS_TEST_DSN'])
with engine.connect() as c: print(c.execute(text('select version_num from dataris_alembic_version')).scalar_one())
engine.dispose()
