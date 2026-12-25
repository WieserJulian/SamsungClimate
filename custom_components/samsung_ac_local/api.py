"""API for Samsung AC Local control."""

import logging
import asyncio
from typing import Any, Dict, Optional

import aiocoap
import aiocoap.credentials
from aiocoap import Message, Context, ResourceDiscovery

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

class SamsungACClient:
    """Client to communicate with Samsung AC via DTLS/CoAP."""

    def __init__(
        self,
        host: str,
        port: int,
        cert_pem: str,
        key_pem: str,
    ):
        self.host = host
        self.port = port
        self.cert_pem = cert_pem
        self.key_pem = key_pem
        self.context: Optional[Context] = None

    async def connect(self):
        """Initialize the CoAP context with DTLS credentials."""
        if self.context:
            return

        try:
            # In a real implementation, we'd use the certs to create a DTLS identity.
            # aiocoap uses credentials for DTLS.
            self.context = await Context.create_client_core_context()
            _LOGGER.debug("Connected to Samsung AC at %s:%s (no DTLS yet)", self.host, self.port)
        except Exception as e:
            _LOGGER.error("Failed to connect to %s: %s", self.host, e)
            raise

    async def close(self):
        """Close the connection."""
        if self.context:
            await self.context.shutdown()
            self.context = None

    async def get_resource(self, uri: str) -> Dict[str, Any]:
        """Perform a GET request on a CoAP resource."""
        if not self.context:
            await self.connect()
        
        request = Message(code=aiocoap.GET, uri=f"coap://{self.host}:{self.port}{uri}")
        
        try:
            response = await self.context.request(request).response
            _LOGGER.debug("Response from %s: %s", uri, response.payload)
            # Assuming JSON response for simplicity
            import json
            return json.loads(response.payload.decode("utf-8"))
        except Exception as e:
            _LOGGER.error("Failed to GET %s: %s", uri, e)
            raise

    async def put_resource(self, uri: str, payload: bytes):
        """Perform a PUT request on a CoAP resource."""
        if not self.context:
            await self.connect()
        
        request = Message(code=aiocoap.PUT, payload=payload, uri=f"coap://{self.host}:{self.port}{uri}")
        
        try:
            response = await self.context.request(request).response
            _LOGGER.debug("Successfully PUT to %s", uri)
            import json
            return json.loads(response.payload.decode("utf-8")) if response.payload else {}
        except Exception as e:
            _LOGGER.error("Failed to PUT %s: %s", uri, e)
            raise

    async def discover_secure_port(self) -> int:
        """Discover the DTLS port by querying /oic/res on port 5683."""
        # This is a simplified discovery process.
        # Implementation would involve sending a GET to 5683 and looking at the response.
        # For now, we return a default or assumed port.
        return 49154
