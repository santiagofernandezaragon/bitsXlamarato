import os

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://pegals:pegals@localhost:5432/pegals",
)
