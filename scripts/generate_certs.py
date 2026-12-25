import os
import subprocess
import sys
from pathlib import Path

CLIENT_UUID = 'ab0b0ac4-aae9-4958-a04d-8ec36fe1b2f9'

def run_command(cmd):
    print(f"Running: {' '.join(cmd)}")
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"Error: {result.stderr}")
        sys.exit(1)
    return result.stdout

def generate_certs(out_dir="./certs"):
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    key_file = out_path / "client.key"
    cert_file = out_path / "client_fullchain.pem"
    
    print(f"Generating certificates in {out_path.resolve()}")

    # 1. Generate RSA 2048-bit private key
    run_command(['openssl', 'genrsa', '-out', str(key_file), '2048'])

    # 2. Create OpenSSL config for the certificate
    # We need the UUID in CN, OU, and SAN
    conf_file = out_path / "openssl.conf"
    conf_content = f"""
[ req ]
distinguished_name = req_distinguished_name
req_extensions = req_ext
prompt = no

[ req_distinguished_name ]
OU = uuid:{CLIENT_UUID}
CN = urn:uuid:{CLIENT_UUID}
O = Samsung Electronics
C = KR

[ req_ext ]
subjectAltName = @alt_names

[ alt_names ]
URI.1 = urn:uuid:{CLIENT_UUID}
URI.2 = uri:uuid:{CLIENT_UUID}
URI.3 = uuid:{CLIENT_UUID}
DNS.1 = {CLIENT_UUID}
"""
    conf_file.write_text(conf_content)

    # 3. Generate self-signed certificate
    # We use -sha256 as it's the modern standard and should work for the "unverified signer" path.
    run_command([
        'openssl', 'req', '-x509', '-new', '-key', str(key_file),
        '-out', str(cert_file), '-days', '3650',
        '-config', str(conf_file), '-sha256'
    ])

    print("\nSuccess!")
    print(f"Private Key: {key_file.resolve()}")
    print(f"Certificate: {cert_file.resolve()}")
    
    # Show the subject to verify
    subj = run_command(['openssl', 'x509', '-noout', '-subject', '-in', str(cert_file)])
    print(f"Subject: {subj.strip()}")

if __name__ == "__main__":
    generate_certs()
