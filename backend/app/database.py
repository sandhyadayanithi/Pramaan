import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

# PostgreSQL is hosted on Neon; the default below is the pooled endpoint. Override it
# with DATABASE_URL in backend/.env to point at another database.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://neondb_owner:npg_rmf9bdulWjY7@ep-royal-glade-b3x4m2ws-pooler."
    "c-4.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require",
)

# Fallback for SQLite in local lightweight testing if configured
if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
