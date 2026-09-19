from sqlalchemy import create_engine  #create_engine is used to create the connection setup between Python and PostgreSQL.
from sqlalchemy.orm import sessionmaker , declarative_base
from dotenv import load_dotenv
import os

load_dotenv() #it wil look for the .env file and load its values
DATABASE_URL = os.getenv("DATABASE_URL") #So Python gets your PostgreSQL connection information without putting your password directly inside database.py.

base= declarative_base() #"Show me which Python classes should become database tables."
engine = create_engine(DATABASE_URL) #creates engne acts as a connection between appcatiom and database

SessionLocal = sessionmaker(
    autocommit = False,
    autoflush=False,
    bind=engine
)

def get_db():
    db = SessionLocal()  #SessionLocal() → creates a database session.

    try:
        yield db # gives that session to our endpoint.
    finally: #makes sure the session is closed afterward.
        db.close() 

        