# E-commerce Backend API

A backend REST API for an e-commerce application built using FastAPI and PostgreSQL.

## Features

- User registration and login
- Password hashing
- JWT authentication
- User profile
- Product CRUD operations
- Product search and price filtering
- Admin authorization
- Order creation
- Order history
- Order details
- Stock management
- Order status management
- Input validation
- PostgreSQL database

## Tech Stack

- Python
- FastAPI
- PostgreSQL
- SQLAlchemy
- Pydantic
- JWT
- pwdlib
- Uvicorn

## Project Structure

```text
ecommercebackend/
│
├── routers/
│   ├── auth.py
│   ├── users.py
│   ├── products.py
│   └── orders.py
│
├── main.py
├── database.py
├── models.py
├── schemas.py
├── oauth2.py
├── utils.py
├── requirements.txt
├── .gitignore
└── README.md