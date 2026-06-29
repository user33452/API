from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.sql import func, update

from app.models.products import Product as ProductModel
from app.models.reviews import Review as ReviewModel
from app.db_depends import get_async_db
from app.schemas import ReviewsCreate
from app.models.users import User as UserModel
from app.auth import get_current_buyer
router = APIRouter(
    prefix="/reviews",
    tags=["reviews"]
)

@router.get("/")
async def get_all_reviews(db: AsyncSession = Depends(get_async_db)):
    """
    Возвращает список всех отзывов.
    """
    result = await db.scalars(select(ReviewModel).where(ReviewModel.is_active==True))
    reviews = result.all()
    return reviews

@router.get("/products/{product_id}/reviews")
async def get_product_reviews(product_id: int, db: AsyncSession = Depends(get_async_db)):
    r = select(ProductModel).where(ProductModel.id == product_id, ProductModel.is_active == True)
    result = await db.scalars(r)
    product = result.first()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found or inactive")

    stmt = select(ReviewModel).where(ReviewModel.product_id == product_id, ReviewModel.is_active == True)
    result = await db.scalars(stmt)
    reviews = result.all()

    return reviews

@router.post("/")
async def create_reviews(
    reviews: ReviewsCreate,
    db: AsyncSession = Depends(get_async_db),
    current_user: UserModel = Depends(get_current_buyer)
):
    product_reviews = await db.scalars(
        select(ProductModel).where(ProductModel.id == reviews.product_id, ProductModel.is_active == True)
    )
    product = product_reviews.first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found or inactive")

    if reviews.grade > 5 or reviews.grade < 1:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)

    result = await db.execute(
        select(func.avg(ReviewModel.grade)).where(
            ReviewModel.product_id == reviews.product_id,
            ReviewModel.is_active == True
        )
    )
    db_reviews = ReviewModel(**reviews.model_dump(), user_id=current_user.id)
    db.add(db_reviews)
    await db.commit()
    await db.refresh(db_reviews)

    avg_rating = result.scalar() or 0.0
    product = await db.get(ProductModel, reviews.product_id)
    product.rating = avg_rating
    await db.commit()

    return db_reviews

@router.delete("/{review_id}")
async def delete_product(
    review_id: int,
    db: AsyncSession = Depends(get_async_db),
):
    result = await db.scalars(
        select(ReviewModel).where(ReviewModel.id == review_id, ReviewModel.is_active == True)
    )
    review = result.first()
    if not review:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Review not found or inactive")
    user = await db.scalars(
        select(UserModel).where(UserModel.id == review.user_id, ReviewModel.is_active == True)
    )
    user_review = user.first()
    if not user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

    await db.execute(
        update(ReviewModel).where(ReviewModel.id == review_id).values(is_active=False)
    )
    await db.commit()
    await db.refresh(review)  # Для возврата is_active = False

    result = await db.execute(
        select(func.avg(ReviewModel.grade)).where(
            ReviewModel.id == review_id,
            ReviewModel.is_active == True
        )
    )
    avg_rating = result.scalar() or 0.0
    product = await db.get(ProductModel, review.product_id)
    product.rating = avg_rating
    await db.commit()

    return {"message": "Review deleted"}