"""make_cert.py - make certs/cert.pem and certs/key.pem for HTTPS while testing on your own computer. [SLAID-7]

   pip install cryptography
   python make_cert.py

The certificate is signed by itself, so the browser warns "Not secure" once: choose Advanced, then continue.
For a public site use a real certificate (for example Let's Encrypt) instead.
"""
import datetime
import ipaddress
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

folder = Path(__file__).resolve().parent / "certs"
folder.mkdir(exist_ok=True)

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"),
                                                    x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                       critical=False)
        .sign(key, hashes.SHA256()))

(folder / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                   serialization.PrivateFormat.TraditionalOpenSSL,
                                                   serialization.NoEncryption()))
(folder / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
print(f"Made {folder / 'cert.pem'} and {folder / 'key.pem'} (valid 365 days). Keep key.pem secret.")
