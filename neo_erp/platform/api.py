"""Platform endpoints: which products exist and which this container serves."""

from fastapi import APIRouter, Request

from neo_erp.platform.products import PRODUCTS

router = APIRouter(prefix="/platform", tags=["platform"])


@router.get("/products")
def list_products(request: Request):
    served = set(getattr(request.app.state, "products", ()))
    return [
        {
            "key": p.key,
            "name": p.name,
            "summary": p.summary,
            "schema": p.schema,
            "status": p.status,
            "served_here": p.key in served,
            "depends_on": list(p.depends_on),
        }
        for p in PRODUCTS
    ]
