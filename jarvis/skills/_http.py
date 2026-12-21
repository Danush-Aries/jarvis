"""Recoverable HTTP, decoding and response-shape failures for public API skills."""

import httpx

API_ERRORS = (
    httpx.HTTPError, httpx.InvalidURL, ValueError, TypeError,
    LookupError, AttributeError, ArithmeticError,
)
