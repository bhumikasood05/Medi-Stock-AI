"""Shared API helper utilities for lookup, pagination, and conflict handling."""

from typing import Type, TypeVar

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


def get_or_404(
    db: Session,
    model: Type[ModelT],
    record_id: int,
    label: str,
) -> ModelT:
    """Fetch a record by primary key or raise a standardized 404 error."""
    instance = db.get(model, record_id)
    if instance is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} with id={record_id} was not found.",
        )
    return instance
