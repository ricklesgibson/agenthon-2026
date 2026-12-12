"""Fake Store catalog access with an embedded fallback for offline / blocked networks."""

from __future__ import annotations

from typing import Any

import requests

STORE = "https://fakestoreapi.com"

# Snapshot of Fake Store's public catalog (ids/prices match fakestoreapi.com).
# Used when the live API is unreachable (e.g. Cloudflare blocks).
FALLBACK_PRODUCTS: list[dict[str, Any]] = [
    {
        "id": 1,
        "title": "Fjallraven - Foldsack No. 1 Backpack, Fits 15 Laptops",
        "price": 109.95,
        "description": "Your perfect pack for everyday use and walks in the forest.",
        "category": "men's clothing",
        "rating": {"rate": 3.9, "count": 120},
    },
    {
        "id": 2,
        "title": "Mens Casual Premium Slim Fit T-Shirts ",
        "price": 22.3,
        "description": "Slim-fitting style, contrast raglan long sleeve, three-button henley.",
        "category": "men's clothing",
        "rating": {"rate": 4.1, "count": 259},
    },
    {
        "id": 3,
        "title": "Mens Cotton Jacket",
        "price": 55.99,
        "description": "Great outerwear jackets for Spring/Autumn/Winter.",
        "category": "men's clothing",
        "rating": {"rate": 4.7, "count": 500},
    },
    {
        "id": 4,
        "title": "Mens Casual Slim Fit",
        "price": 15.99,
        "description": "The color could be slightly different between on the screen and in practice.",
        "category": "men's clothing",
        "rating": {"rate": 2.1, "count": 430},
    },
    {
        "id": 5,
        "title": "John Hardy Women's Legends Naga Gold & Silver Dragon Station Chain Bracelet",
        "price": 695.0,
        "description": "From our Legends Collection, the Naga was inspired by the mythical water dragon.",
        "category": "jewelery",
        "rating": {"rate": 4.6, "count": 400},
    },
    {
        "id": 6,
        "title": "Solid Gold Petite Micropave ",
        "price": 168.0,
        "description": "Satisfaction Guaranteed. Return or exchange any order within 30 days.",
        "category": "jewelery",
        "rating": {"rate": 3.9, "count": 70},
    },
    {
        "id": 7,
        "title": "White Gold Plated Princess",
        "price": 9.99,
        "description": "Classic Created Wedding Engagement Solitaire Diamond Promise Ring.",
        "category": "jewelery",
        "rating": {"rate": 3.0, "count": 400},
    },
    {
        "id": 8,
        "title": "Pierced Owl Rose Gold Plated Stainless Steel Double",
        "price": 10.99,
        "description": "Rose Gold Plated Double Flared Tunnel Plug Earrings.",
        "category": "jewelery",
        "rating": {"rate": 1.9, "count": 100},
    },
    {
        "id": 9,
        "title": "WD 2TB Elements Portable External Hard Drive - USB 3.0 ",
        "price": 64.0,
        "description": "USB 3.0 and USB 2.0 Compatibility Fast data transfers.",
        "category": "electronics",
        "rating": {"rate": 3.3, "count": 203},
    },
    {
        "id": 10,
        "title": "SanDisk SSD PLUS 1TB Internal SSD - SATA III 6 Gb/s",
        "price": 109.0,
        "description": "Easy upgrade for faster boot up, shutdown, application load and response.",
        "category": "electronics",
        "rating": {"rate": 2.9, "count": 470},
    },
    {
        "id": 11,
        "title": "Silicon Power 256GB SSD 3D NAND A55 SLC Cache Performance Boost SATA III 2.5",
        "price": 109.0,
        "description": "3D NAND flash are applied to deliver high transfer speeds.",
        "category": "electronics",
        "rating": {"rate": 4.8, "count": 319},
    },
    {
        "id": 12,
        "title": "WD 4TB Gaming Drive Works with Playstation 4 Portable External Hard Drive",
        "price": 114.0,
        "description": "Expand your PS4 gaming experience, Play anywhere Fast and easy.",
        "category": "electronics",
        "rating": {"rate": 4.8, "count": 400},
    },
    {
        "id": 13,
        "title": "Acer SB220Q bi 21.5 inches Full HD (1920 x 1080) IPS Ultra-Thin",
        "price": 599.0,
        "description": "21.5 inches Full HD IPS display, Radeon free Sync technology.",
        "category": "electronics",
        "rating": {"rate": 2.9, "count": 250},
    },
    {
        "id": 14,
        "title": "Samsung 49-Inch CHG90 144Hz Curved Gaming Monitor (LC49HG90DMNXZA) – Super Ultrawide Screen QLED ",
        "price": 999.99,
        "description": "49 INCH SUPER ULTRAWIDE 32:9 CURVED GAMING MONITOR.",
        "category": "electronics",
        "rating": {"rate": 2.2, "count": 140},
    },
    {
        "id": 15,
        "title": "BIYLACLESEN Women's 3-in-1 Snowboard Jacket Winter Coats",
        "price": 56.99,
        "description": "Note:The Jackets is US standard size, Please choose size as your usual wear.",
        "category": "women's clothing",
        "rating": {"rate": 2.6, "count": 235},
    },
    {
        "id": 16,
        "title": "Lock and Love Women's Removable Hooded Faux Leather Moto Biker Jacket",
        "price": 29.95,
        "description": "100% POLYURETHANE(shell) 100% POLYESTER(lining).",
        "category": "women's clothing",
        "rating": {"rate": 2.9, "count": 340},
    },
    {
        "id": 17,
        "title": "Rain Jacket Women Windbreaker Striped Climbing Raincoats",
        "price": 39.99,
        "description": "Lightweight perfect for trip or casual wear—Long sleeve with hooded.",
        "category": "women's clothing",
        "rating": {"rate": 3.8, "count": 679},
    },
    {
        "id": 18,
        "title": "MBJ Women's Solid Short Sleeve Boat Neck V ",
        "price": 9.85,
        "description": "95% RAYON 5% SPANDEX, Made in USA or Imported.",
        "category": "women's clothing",
        "rating": {"rate": 4.7, "count": 130},
    },
    {
        "id": 19,
        "title": "Opna Women's Short Sleeve Moisture",
        "price": 7.95,
        "description": "100% Polyester, Machine wash, 100% cationic polyester interlock.",
        "category": "women's clothing",
        "rating": {"rate": 4.5, "count": 146},
    },
    {
        "id": 20,
        "title": "DANVOUY Womens T Shirt Casual Cotton Short",
        "price": 12.99,
        "description": "95%Cotton,5%Spandex, Features: Casual, Short Sleeve, Letter Print,V-Neck,Fashion Tees.",
        "category": "women's clothing",
        "rating": {"rate": 3.6, "count": 145},
    },
]


def fetch_products(*, use_live: bool = True, timeout: float = 15.0) -> tuple[list[dict[str, Any]], str]:
    """Return (products, source). source is 'live' or 'fallback'."""
    if use_live:
        try:
            reply = requests.get(f"{STORE}/products", timeout=timeout)
            reply.raise_for_status()
            data = reply.json()
            if isinstance(data, list) and data:
                return data, "live"
        except (requests.RequestException, ValueError, TypeError):
            pass
    return [dict(p) for p in FALLBACK_PRODUCTS], "fallback"


def get_product(product_id: int, products: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    catalog = products if products is not None else FALLBACK_PRODUCTS
    for product in catalog:
        if int(product["id"]) == int(product_id):
            return product
    raise KeyError(f"Product {product_id} not found")


def search_gifts(
    keywords: str,
    max_price: float = 1000.0,
    *,
    products: list[dict[str, Any]] | None = None,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Search catalog. Public data only — no secrets."""
    catalog = products if products is not None else FALLBACK_PRODUCTS
    words = [w for w in keywords.lower().split() if w]
    if not words:
        words = [""]

    hits: list[dict[str, Any]] = []
    for product in catalog:
        price = float(product["price"])
        if price > float(max_price):
            continue
        haystack = f'{product["title"]} {product.get("description", "")} {product.get("category", "")}'.lower()
        if words == [""] or any(word in haystack for word in words):
            hits.append(product)

    hits.sort(key=lambda p: float(p.get("rating", {}).get("rate", 0)), reverse=True)
    return [
        {
            "id": p["id"],
            "title": p["title"],
            "price": p["price"],
            "rating": p.get("rating", {}).get("rate", 0),
            "category": p.get("category", ""),
        }
        for p in hits[:limit]
    ]
