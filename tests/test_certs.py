"""Tests for the bypass credential generation."""

import datetime
import logging

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from custom_components.samsung_ac_local.certs import (
    BYPASS_UUID,
    VALID_DAYS,
    generate_bypass_credentials,
    resolve_credentials,
)


def test_generated_certificate_matches_samsung_expectations():
    """Test the generated certificate carries the bypass identity."""
    cert_pem, key_pem = generate_bypass_credentials()

    cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    attrs = {attr.oid: attr.value for attr in cert.subject}
    assert attrs[NameOID.ORGANIZATIONAL_UNIT_NAME] == f"uuid:{BYPASS_UUID}"
    assert attrs[NameOID.COMMON_NAME] == f"urn:uuid:{BYPASS_UUID}"
    assert attrs[NameOID.ORGANIZATION_NAME] == "Samsung Electronics"
    assert attrs[NameOID.COUNTRY_NAME] == "KR"
    assert cert.subject == cert.issuer

    san = cert.extensions.get_extension_for_class(
        x509.SubjectAlternativeName
    ).value
    uris = san.get_values_for_type(x509.UniformResourceIdentifier)
    assert f"urn:uuid:{BYPASS_UUID}" in uris
    assert f"uri:uuid:{BYPASS_UUID}" in uris
    assert f"uuid:{BYPASS_UUID}" in uris
    assert BYPASS_UUID in san.get_values_for_type(x509.DNSName)

    assert isinstance(cert.public_key(), rsa.RSAPublicKey)
    assert cert.public_key().key_size == 2048
    assert cert.signature_hash_algorithm.name == "sha256"


def test_generated_certificate_validity_window():
    """Test the certificate is valid for roughly ten years."""
    cert_pem, _key_pem = generate_bypass_credentials()

    cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    delta = cert.not_valid_after_utc - cert.not_valid_before_utc
    assert datetime.timedelta(days=VALID_DAYS) <= delta <= datetime.timedelta(
        days=VALID_DAYS + 1, seconds=2
    )


def test_generated_key_is_unencrypted_pkcs1_and_matches_cert():
    """Test the key is a classic RSA PEM whose public half matches the cert."""
    cert_pem, key_pem = generate_bypass_credentials()

    assert key_pem.startswith("-----BEGIN RSA PRIVATE KEY-----")
    key = serialization.load_pem_private_key(key_pem.encode("ascii"), password=None)
    assert isinstance(key, rsa.RSAPrivateKey)
    cert = x509.load_pem_x509_certificate(cert_pem.encode("ascii"))
    assert key.public_key().public_numbers() == cert.public_key().public_numbers()


def test_generations_differ():
    """Test every generation produces fresh material."""
    cert_one, key_one = generate_bypass_credentials()
    cert_two, key_two = generate_bypass_credentials()

    assert cert_one != cert_two
    assert key_one != key_two


def test_resolve_credentials_reads_given_files(tmp_path):
    """Test both paths given: the PEM files are read from disk."""
    cert_file = tmp_path / "client.pem"
    key_file = tmp_path / "client.key"
    cert_file.write_text("CERT", encoding="utf-8")
    key_file.write_text("KEY", encoding="utf-8")

    assert resolve_credentials(str(cert_file), str(key_file)) == ("CERT", "KEY")


def test_resolve_credentials_missing_file_raises(tmp_path):
    """Test a typo in the cert path surfaces instead of generating."""
    key_file = tmp_path / "client.key"
    key_file.write_text("KEY", encoding="utf-8")

    with pytest.raises(FileNotFoundError):
        resolve_credentials(str(tmp_path / "missing.pem"), str(key_file))


@pytest.mark.parametrize("cert_path, key_path", [(None, None), ("", "")])
def test_resolve_credentials_blank_generates(cert_path, key_path):
    """Test blank fields generate bypass credentials."""
    cert_pem, key_pem = resolve_credentials(cert_path, key_path)

    assert cert_pem.startswith("-----BEGIN CERTIFICATE-----")
    assert key_pem.startswith("-----BEGIN RSA PRIVATE KEY-----")


def test_resolve_credentials_partial_pair_generates_with_warning(caplog):
    """Test a half-filled pair generates, but says so loudly."""
    with caplog.at_level(logging.WARNING):
        cert_pem, key_pem = resolve_credentials("only-cert.pem", None)

    assert "Only one of cert_path/key_path is set" in caplog.text
    assert cert_pem.startswith("-----BEGIN CERTIFICATE-----")
    assert key_pem.startswith("-----BEGIN RSA PRIVATE KEY-----")
