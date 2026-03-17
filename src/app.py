"""
Rack City eCommerce API

An eCommerce store for selling storage racking.
- Customers authenticate via OAuth (Google, Microsoft, or Apple).
- Admin users authenticate via Microsoft Entra ID.
- Admin users can be provisioned via SCIM 2.0.
"""

import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from src.auth import (
    create_admin_auth_redirect,
    create_oauth_redirect,
    get_current_admin_user,
    get_current_user,
    handle_admin_auth_callback,
    handle_oauth_callback,
)
from src.scim import router as scim_router

app = FastAPI(
    title="Rack City API",
    description="eCommerce API for Rack City — your storage racking specialist",
)

# Mount static files
current_dir = Path(__file__).parent
app.mount("/static", StaticFiles(directory=os.path.join(current_dir, "static")), name="static")

# Include SCIM router
app.include_router(scim_router, prefix="/scim/v2", tags=["SCIM"])

# ── In-memory product inventory ──────────────────────────────────────────────
products = {
    "heavy-duty-pallet-rack": {
        "id": "heavy-duty-pallet-rack",
        "name": "Heavy Duty Pallet Rack",
        "description": "Industrial-grade pallet racking system, 2000 kg capacity per level",
        "price": 1299.99,
        "category": "Pallet Racking",
        "stock": 15,
        "sku": "PDR-HD-001",
        "dimensions": {"height": "3000mm", "width": "2700mm", "depth": "1100mm"},
    },
    "longspan-shelving": {
        "id": "longspan-shelving",
        "name": "Longspan Shelving Unit",
        "description": "Versatile longspan shelving for medium-weight storage, 500 kg per shelf",
        "price": 549.99,
        "category": "Shelving",
        "stock": 30,
        "sku": "LSS-MED-001",
        "dimensions": {"height": "2400mm", "width": "2700mm", "depth": "600mm"},
    },
    "cantilever-rack": {
        "id": "cantilever-rack",
        "name": "Cantilever Rack",
        "description": "Ideal for long, awkward items like pipes, timber and furniture",
        "price": 899.99,
        "category": "Speciality Racking",
        "stock": 20,
        "sku": "CNT-STD-001",
        "dimensions": {"height": "2400mm", "width": "1500mm", "arm_length": "600mm"},
    },
    "wire-mesh-deck": {
        "id": "wire-mesh-deck",
        "name": "Wire Mesh Deck Panel",
        "description": "Safety wire mesh decking for pallet racking, 1200×1100 mm",
        "price": 79.99,
        "category": "Accessories",
        "stock": 100,
        "sku": "WMD-STD-001",
        "dimensions": {"length": "1200mm", "width": "1100mm"},
    },
    "mobile-shelving": {
        "id": "mobile-shelving",
        "name": "Mobile Shelving System",
        "description": "Space-saving mobile shelving on rails, doubles storage capacity",
        "price": 2499.99,
        "category": "Mobile Storage",
        "stock": 5,
        "sku": "MOB-SYS-001",
        "dimensions": {"height": "2400mm", "width": "3600mm", "depth": "600mm"},
    },
}


# ── Customer Storefront ───────────────────────────────────────────────────────

@app.get("/")
def root():
    return RedirectResponse(url="/static/index.html")


@app.get("/products")
def list_products(category: str = None):
    """List all available products, optionally filtered by category."""
    if category:
        return {k: v for k, v in products.items() if v["category"].lower() == category.lower()}
    return products


@app.get("/products/{product_id}")
def get_product(product_id: str):
    """Get details for a specific product."""
    if product_id not in products:
        raise HTTPException(status_code=404, detail="Product not found")
    return products[product_id]


# ── Customer OAuth Authentication ─────────────────────────────────────────────

@app.get("/auth/login/{provider}", name="customer_login")
async def customer_login(request: Request, provider: str):
    """Initiate OAuth login for customers (google, microsoft, or apple)."""
    supported = ["google", "microsoft", "apple"]
    if provider not in supported:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported provider. Supported: {', '.join(supported)}",
        )
    redirect_url = await create_oauth_redirect(request, provider)
    return RedirectResponse(url=redirect_url)


@app.get("/auth/callback/{provider}", name="customer_auth_callback")
async def customer_auth_callback(request: Request, provider: str):
    """Handle OAuth callback from identity provider."""
    result = await handle_oauth_callback(request, provider)
    response = RedirectResponse(url="/static/index.html")
    response.set_cookie("access_token", result["access_token"], httponly=True, samesite="lax")
    return response


@app.post("/auth/logout")
async def customer_logout():
    """Logout customer."""
    response = JSONResponse({"message": "Logged out successfully"})
    response.delete_cookie("access_token")
    return response


@app.get("/auth/me")
async def get_customer_profile(current_user: dict = Depends(get_current_user)):
    """Get current customer profile."""
    return current_user


# ── Admin Authentication (Entra ID) ──────────────────────────────────────────

@app.get("/admin")
def admin_root():
    return RedirectResponse(url="/static/admin.html")


@app.get("/admin/auth/login", name="admin_login")
async def admin_login(request: Request):
    """Initiate Entra ID authentication for admin users."""
    redirect_url = await create_admin_auth_redirect(request)
    return RedirectResponse(url=redirect_url)


@app.get("/admin/auth/callback", name="admin_auth_callback")
async def admin_auth_callback(request: Request):
    """Handle Entra ID callback for admin users."""
    result = await handle_admin_auth_callback(request)
    response = RedirectResponse(url="/static/admin.html")
    response.set_cookie("admin_token", result["access_token"], httponly=True, samesite="lax")
    return response


@app.post("/admin/auth/logout")
async def admin_logout():
    """Logout admin user."""
    response = JSONResponse({"message": "Logged out successfully"})
    response.delete_cookie("admin_token")
    return response


@app.get("/admin/me")
async def get_admin_profile(current_user: dict = Depends(get_current_admin_user)):
    """Get current admin user profile."""
    return current_user


# ── Admin Inventory Management ────────────────────────────────────────────────

@app.post("/admin/products")
async def create_product(product: dict, current_user: dict = Depends(get_current_admin_user)):
    """Create a new product (admin only)."""
    product_id = product.get("id") or product.get("name", "").lower().replace(" ", "-")
    if not product_id:
        raise HTTPException(status_code=400, detail="Product id or name is required")
    if product_id in products:
        raise HTTPException(status_code=409, detail="Product already exists")
    products[product_id] = {"id": product_id, **product}
    return products[product_id]


@app.put("/admin/products/{product_id}")
async def update_product(
    product_id: str,
    updates: dict,
    current_user: dict = Depends(get_current_admin_user),
):
    """Update a product (admin only)."""
    if product_id not in products:
        raise HTTPException(status_code=404, detail="Product not found")
    products[product_id].update(updates)
    return products[product_id]


@app.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, current_user: dict = Depends(get_current_admin_user)):
    """Delete a product (admin only)."""
    if product_id not in products:
        raise HTTPException(status_code=404, detail="Product not found")
    del products[product_id]
    return {"message": f"Product {product_id} deleted"}
