from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.security import get_current_admin
from app.core.cache import cache 
from app.database import get_session
from app.models.product import Product
from app.schemas.product import ProductCreate, ProductRead, ProductUpdate

router = APIRouter()


@router.get("/products", response_model=list[ProductRead])
async def list_products(
    response: Response,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_session),
):
    key = f"products:list:v{await cache.products_version()}:{limit}:{offset}"
    cached = await cache.get_json(key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return cached

    query = select(Product).order_by(Product.id).limit(limit).offset(offset)
    result = await session.execute(query)
    data = [ProductRead.model_validate(p).model_dump(mode="json") for p in result.scalars().all()]

    await cache.set_json(key, data)
    response.headers["X-Cache"] = "MISS"
    return data


@router.get("/products/{product_id}", response_model=ProductRead)
async def get_product(
    product_id: int,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    key = f"products:item:v{await cache.products_version()}:{product_id}"
    cached = await cache.get_json(key)
    if cached is not None:
        response.headers["X-Cache"] = "HIT"
        return cached

    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    data = ProductRead.model_validate(product).model_dump(mode="json")
    await cache.set_json(key, data)
    response.headers["X-Cache"] = "MISS"
    return data


@router.post(
    "/products",
    response_model=ProductRead,
    status_code=201,
    dependencies=[Depends(get_current_admin)],
)
async def create_product(data: ProductCreate, session: AsyncSession = Depends(get_session)):
    product = Product(**data.model_dump())
    session.add(product)
    await session.commit()
    await cache.invalidate_products()
    await session.refresh(product)
    return product


@router.patch(
    "/products/{product_id}",
    response_model=ProductRead,
    dependencies=[Depends(get_current_admin)],
)
async def update_product(
    product_id: int,
    data: ProductUpdate,
    session: AsyncSession = Depends(get_session),
):
    product = await session.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(product, field, value)

    session.add(product)
    await session.commit()
    await cache.invalidate_products()
    await session.refresh(product)
    return product