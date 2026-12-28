"""Synthetic data. Dates are fixed, not relative to today's date."""
KNOWLEDGE_BASE = {
    "return_policy": (
        "Items can be returned within 30 days of delivery for a full refund. "
        "Items must be in original packaging and unused. Electronics have a "
        "15-day return window. Sale items are final sale."
    ),
    "shipping_policy": (
        "Standard shipping takes 5-7 business days. Express shipping takes "
        "2-3 business days. Free shipping on orders over $50. International "
        "shipping takes 10-15 business days."
    ),
    "warranty_info": (
        "All electronics come with a 1-year manufacturer warranty. Extended "
        "warranty plans are available for purchase within 30 days of delivery. "
        "Warranty covers manufacturing defects, not accidental damage."
    ),
    "account_help": (
        "To reset your password, click 'Forgot Password' on the login page. "
        "To update your email, go to Settings > Account > Email. To delete "
        "your account, contact support with your account email."
    ),
    "payment_methods": (
        "We accept Visa, Mastercard, American Express, PayPal, and Apple Pay. "
        "Gift cards can be applied at checkout. Installment plans are available "
        "via Klarna for orders over $100."
    ),
}

ORDERS_DB = {
    "ORD-12345": {
        "order_id": "ORD-12345", "customer_email": "alice@example.com",
        "status": "shipped",
        "items": [{"name": "Wireless Headphones", "qty": 1, "price": 79.99}],
        "tracking_number": "1Z999AA10123456784", "carrier": "UPS",
        "shipped_date": "2025-06-08", "estimated_delivery": "2025-06-13",
        "total": 79.99,
    },
    "ORD-67890": {
        "order_id": "ORD-67890", "customer_email": "bob@example.com",
        "status": "processing",
        "items": [
            {"name": "USB-C Hub", "qty": 2, "price": 34.99},
            {"name": "Laptop Stand", "qty": 1, "price": 49.99},
        ],
        "tracking_number": None, "carrier": None,
        "shipped_date": None, "estimated_delivery": "2025-06-18",
        "total": 119.97,
    },
    "ORD-11111": {
        "order_id": "ORD-11111", "customer_email": "carol@example.com",
        "status": "delivered",
        "items": [{"name": "Mechanical Keyboard", "qty": 1, "price": 129.99}],
        "tracking_number": "9400111899223100001", "carrier": "USPS",
        "shipped_date": "2025-06-01", "estimated_delivery": "2025-06-06",
        "total": 129.99,
    },
}

QUESTIONS = (
    "Where is my order ORD-12345?",
    "What is your return policy?",
    "I want to return order ORD-11111",
    "This is ridiculous! I have been waiting 3 weeks for my refund. "
    "I want to speak to a manager right now!",
    "What happened to order ORD-99999?",
)
