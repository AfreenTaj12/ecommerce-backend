from fastapi import FastAPI
from database import base , engine
import models
from routers import auth , users,products,orders

app = FastAPI()


base.metadata.create_all(bind=engine)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(products.router)
app.include_router(orders.router)

@app.get("/")
def home():
    return{"message":"E-commerce Backend API is running!"}

