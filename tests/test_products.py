import requests

def test_get_products():
    response = requests.get("http://127.0.0.1:8000/products/")

    assert response.status_code == 200

    
def test_get_product_not_found():
    response = requests.get("http://127.0.0.1:8000/products/99999")

    assert response.status_code == 404

def test_create_product_without_auth():

    product_data ={
    "name": "Laptop",
    "description": "Dell laptop",
    "price": 50000,
    "stock": 10,
    "category": "Electronics"
}

    response = requests.post(
        "http://127.0.0.1:8000/products/",
        json=product_data
    )

    assert response.status_code == 401