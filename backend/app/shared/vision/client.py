"""Shared client for the local vision model."""

from base64 import b64encode

import requests


def image_data_url(image: bytes, media_type: str) -> str:
    encoded = b64encode(image).decode("ascii")
    return f"data:{media_type};base64,{encoded}"


def create_completion(base_url, payload, *, timeout):
    return requests.post(f"{base_url}/chat/completions", json=payload, timeout=timeout)
