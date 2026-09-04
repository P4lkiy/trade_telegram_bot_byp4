from fastapi import FastAPI

from app.api.access_codes import router as access_codes_router
from app.api.admin_products import router as admin_products_router
from app.api.auth import router as auth_router
from app.api.delivery_methods import router as delivery_methods_router
from app.api.me import router as me_router
from app.api.admin_delivery_methods import router as admin_delivery_methods_router
from app.api.orders import router as orders_router
from app.api.order_history import router as order_history_router
from app.api.payment_webhooks import router as payment_webhooks_router
from app.api.webhooks import router as webhooks_router
from app.api.admin_access_codes import router as admin_access_codes_router
from app.api.admin_users import router as admin_users_router
from app.api.admin_orders import router as admin_orders_router
from app.api.catalog import router as catalog_router
from app.api.carts import router as carts_router
from app.core.config import settings

app = FastAPI(title=settings.app_name)
app.include_router(webhooks_router)
app.include_router(auth_router)
app.include_router(delivery_methods_router)
app.include_router(me_router)
app.include_router(access_codes_router)
app.include_router(admin_products_router)
app.include_router(admin_delivery_methods_router)
app.include_router(admin_access_codes_router)
app.include_router(admin_users_router)
app.include_router(admin_orders_router)
app.include_router(catalog_router)
app.include_router(carts_router)
app.include_router(orders_router)
app.include_router(order_history_router)
app.include_router(payment_webhooks_router)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "env": settings.app_env}
