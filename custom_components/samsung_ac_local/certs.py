"""Generation of the Samsung bypass DTLS client credentials.

The AC's factory ACL only accepts DTLS clients that present a certificate
carrying the Samsung bypass UUID in its subject; it trusts that identity,
not any particular key (verified: a freshly generated key is accepted just
like one produced by scripts/generate_certs.py). So when the user does not
provide their own certificate and key files, the integration generates a
matching pair in memory at setup time — no files to copy, no secrets to
store, nothing in git.
"""

from __future__ import annotations

import datetime
import logging

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from .api import read_pem_file

_LOGGER = logging.getLogger(__name__)

BYPASS_UUID = "ab0b0ac4-aae9-4958-a04d-8ec36fe1b2f9"
KEY_SIZE = 2048
VALID_DAYS = 3650


def generate_bypass_credentials() -> tuple[str, str]:
    """Generate a fresh self-signed certificate and key as PEM strings.

    Blocking and CPU-bound (RSA key generation): run it in an executor.
    The parameters mirror scripts/generate_certs.py, which the device is
    known to accept.
    """
    key = rsa.generate_private_key(public_exponent=65537, key_size=KEY_SIZE)
    subject = x509.Name(
        [
            x509.NameAttribute(
                NameOID.ORGANIZATIONAL_UNIT_NAME, f"uuid:{BYPASS_UUID}"
            ),
            x509.NameAttribute(NameOID.COMMON_NAME, f"urn:uuid:{BYPASS_UUID}"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Samsung Electronics"),
            x509.NameAttribute(NameOID.COUNTRY_NAME, "KR"),
        ]
    )
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=VALID_DAYS))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.UniformResourceIdentifier(f"urn:uuid:{BYPASS_UUID}"),
                    x509.UniformResourceIdentifier(f"uri:uuid:{BYPASS_UUID}"),
                    x509.UniformResourceIdentifier(f"uuid:{BYPASS_UUID}"),
                    x509.DNSName(BYPASS_UUID),
                ]
            ),
            critical=False,
        )
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None), critical=True
        )
        .sign(key, hashes.SHA256())
    )
    cert_pem = certificate.public_bytes(serialization.Encoding.PEM).decode("ascii")
    key_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    return cert_pem, key_pem


def resolve_credentials(
    cert_path: str | None, key_path: str | None
) -> tuple[str, str]:
    """Blocking: read the PEM files, or generate bypass credentials.

    Both paths given: read them (a missing file raises, so the user hears
    about a typo instead of silently getting generated credentials).
    Otherwise — blank fields, or a stray half-filled pair — generate, so
    setup never fails over credentials.
    """
    if cert_path and key_path:
        return read_pem_file(cert_path), read_pem_file(key_path)
    if cert_path or key_path:
        _LOGGER.warning(
            "Only one of cert_path/key_path is set; generating bypass credentials"
        )
    return generate_bypass_credentials()
