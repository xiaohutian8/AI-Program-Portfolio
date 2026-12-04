"""
3. Defining Schemas with Pydantic Practice

- The basic form: class X(BaseModel)
- Adding constraints with Field(..., gt=0, min_length=, max_length=)
- Nested models (list[Tag])
- Validating responses the same way with response_model

Run (from the folder containing this file):
    uvicorn ex3_pydantic_schema:app --reload

Check:
    At http://localhost:8000/docs, call POST /items twice.
    1) Valid values : {"title": "Laptop", "price": 1500000, "tags": [{"name": "Electronics"}]}
       -> 200 response
    2) Intentionally invalid values : {"title": "", "price": -1, "tags": []}
       -> 422 response. Read loc/msg to see which fields failed and why.
"""
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="3. Pydantic Schema Definition Practice")


# Nested models are also just defined as classes that inherit from BaseModel.
class Tag(BaseModel):
    name: str = Field(..., min_length=1, description="Tag name (at least 1 character)")


class ItemCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=50, description="1-50 characters")
    price: float = Field(..., gt=0, description="Must be greater than 0")
    tags: list[Tag] = Field(..., min_length=1, description="At least 1 tag required")


# Response-only schema - it can have a different shape from the request schema (ItemCreate).
class ItemResponse(BaseModel):
    id: int
    title: str
    price: float
    tag_count: int


@app.post("/items", response_model=ItemResponse)
def create_item(item: ItemCreate):
    # When response_model is specified, whatever you return here,
    # FastAPI validates and serializes it once more into the ItemResponse shape.
    return ItemResponse(id=1, title=item.title, price=item.price, tag_count=len(item.tags))
