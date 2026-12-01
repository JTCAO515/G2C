"""Generate the rig's private CA and a server cert for the fake provider hostnames (host side)."""
import datetime
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

OUT = Path(__file__).resolve().parent / '.rig' / 'ca'
HOSTS = ['dashscope.aliyuncs.com', 'restapi.amap.com', 'fakes']


def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    if (OUT / 'ca.pem').exists():
        return
    now = datetime.datetime.now(datetime.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (x509.CertificateBuilder().subject_name(name('g2c-perf-rig-ca')).issuer_name(name('g2c-perf-rig-ca'))
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=60))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .sign(ca_key, hashes.SHA256()))
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder().subject_name(name(HOSTS[0])).issuer_name(ca.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=60))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(h) for h in HOSTS]), critical=False)
            .sign(ca_key, hashes.SHA256()))
    (OUT / 'ca.pem').write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (OUT / 'server.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (OUT / 'server.key').write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    (OUT / 'server.key').chmod(0o644)  # test-only key; the container reads it as root


if __name__ == '__main__':
    main()
