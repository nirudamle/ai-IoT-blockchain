from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.backends import default_backend

class PipelineSigner:
    def __init__(self, cfg):
        with open(cfg["private_key_pem"], "rb") as f:
            self._key = serialization.load_pem_private_key(f.read(), password=None, backend=default_backend())
        pub = self._key.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        self.fingerprint = pub.hex()[:32]  # short fp

    def sign(self, data_bytes: bytes) -> str:
        sig = self._key.sign(data_bytes, ec.ECDSA(hashes.SHA256()))
        return sig.hex()
