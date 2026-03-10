from fastapi import Request
from fastapi.responses import Response


async def security_headers_middleware(request: Request, call_next):
    """Add security headers to all responses"""

    response = await call_next(request)

    # Security headers
    security_headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "X-XSS-Protection": "1; mode=block",
        "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(),",
    }

    for header, value in security_headers.items():
        response.headers[header] = value

    return response
