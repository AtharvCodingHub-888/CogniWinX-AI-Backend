"""Shared rate limiter instance."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from src.config.env import settings

# 100/minute in development to prevent lockouts, 30/minute in production
default_limit = "100/minute" if settings.is_development else "30/minute"

limiter = Limiter(key_func=get_remote_address, default_limits=[default_limit])

