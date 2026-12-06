from fastapi import APIRouter

from app.api.v2 import admin, ops, sales

api_v2_router = APIRouter(tags=["v2"])
api_v2_router.include_router(sales.router)
api_v2_router.include_router(admin.router)
api_v2_router.include_router(ops.router)
