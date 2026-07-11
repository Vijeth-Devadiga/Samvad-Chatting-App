"""WebSocket URL routing for Django Channels."""
from django.urls import re_path
from .consumer import SamvadConsumer

websocket_urlpatterns = [
    re_path(r"^ws/$", SamvadConsumer.as_asgi()),
]
