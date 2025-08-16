import hashlib
import json

def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()

def norm_json(obj) -> bytes:
    # stable, deterministic JSON
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()

def hash_event(e: dict) -> bytes:
    # minimal stable hash material
    payload_hash = sha256(norm_json(e["payload"]))
    parts = [
        str(e["sensor_id"]).encode(),
        str(e["ts"]).encode(),
        e["status"].encode(),
        e["source"].encode(),
        e["model_version"].encode(),
        payload_hash
    ]
    m = hashlib.sha256()
    for p in parts: m.update(p)
    return m.digest()

def build_tree(leaves: list[bytes]):
    if not leaves:
        return b"\x00"*32, []
    layer = leaves[:]
    proofs = [[] for _ in leaves]
    idxs = list(range(len(leaves)))

    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
            idxs.append(idxs[-1])
        next_layer, next_idxs = [], []
        for i in range(0, len(layer), 2):
            left, right = layer[i], layer[i+1]
            parent = sha256(left + right)
            next_layer.append(parent)
            next_idxs.append(i//2)
            # record sibling for proof
            for child_off, sib in ((i, right), (i+1, left)):
                if child_off < len(proofs):
                    proofs[child_off//1].append(sib)
        layer, idxs = next_layer, next_idxs
    root = layer[0]
    # proofs list aligned to original leaves order
    return root, proofs
