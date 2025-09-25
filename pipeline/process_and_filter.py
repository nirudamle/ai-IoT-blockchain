# ================================
# process_and_filter.py  (REAL-TIME, PER-SENSOR, ENCRYPTED STORAGE)
# ================================

import os
import json
import yaml
import time
import math
import base64
import hashlib
import warnings
import socket
import ssl
import threading
import queue
from datetime import datetime

import pandas as pd
import numpy as np
import joblib

from sklearn.preprocessing import MinMaxScaler

# ML
warnings.filterwarnings('ignore')
try:
    import tensorflow as tf
    from tensorflow.keras.models import Sequential
    from tensorflow.keras.layers import LSTM, Dense
except ImportError as e:
    print(f"❌ TensorFlow import error: {e}")
    raise

# Crypto / Blockchain / DB
from web3 import Web3
from pymongo import MongoClient

# RSA signing (optional)
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend

# Symmetric encryption (AES-GCM)
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


# -------------------------------
# Config loader (YAML)
# -------------------------------
def load_config(path="config.yaml"):
    if not os.path.exists(path):
        raise FileNotFoundError(f"Config file not found: {path}")
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


# -------------------------------
# Signer (optional RSA-PSS over SHA256)
# -------------------------------
class Signer:
    def __init__(self, private_key_path=None):
        self.private_key = None
        if private_key_path and os.path.exists(private_key_path):
            try:
                with open(private_key_path, "rb") as key_file:
                    self.private_key = serialization.load_pem_private_key(
                        key_file.read(),
                        password=None,
                        backend=default_backend()
                    )
                print("🔐 Signer: private key loaded")
            except Exception as e:
                print(f"⚠️ Signer: failed to load private key: {e}")
        else:
            print("ℹ️ Signer: no private key configured, signatures will be omitted")

    def sign(self, payload: bytes) -> str | None:
        if not self.private_key:
            return None
        signature = self.private_key.sign(
            payload,
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH),
            hashes.SHA256(),
        )
        return signature.hex()


# -------------------------------
# AES-GCM helper
# -------------------------------
class Encryptor:
    def __init__(self, b64_key: str | None):
        if not b64_key:
            raise ValueError("security.encryption_key (base64) is required for Mongo encryption")
        key = base64.b64decode(b64_key)
        if len(key) not in (16, 24, 32):
            raise ValueError("encryption_key must decode to 16/24/32 bytes (AES-128/192/256)")
        self.aesgcm = AESGCM(key)

    def encrypt_json(self, obj: dict, aad: bytes | None = None) -> dict:
        """
        Encrypts obj (JSON) → returns {nonce, ciphertext, tag} base64.
        """
        nonce = os.urandom(12)
        pt = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ct = self.aesgcm.encrypt(nonce, pt, aad)
        # AESGCM returns ciphertext|tag together in cryptography; split last 16 bytes for clarity
        ciphertext, tag = ct[:-16], ct[-16:]
        return {
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ciphertext).decode(),
            "tag": base64.b64encode(tag).decode(),
        }


# -------------------------------
# Blockchain writer
# Contract: commitBatch(bytes32 rootHash, uint256 startTs, uint256 endTs, uint32 count, string modelVersion)
# We keep this ABI but we embed per-record metadata (sensor_id, moteid, timestamp, epoch)
# into the modelVersion JSON so it is on-chain (event logs) along with the rootHash argument.
# -------------------------------
class BlockchainWriter:
    def __init__(self, cfg_blockchain: dict):
        self.rpc_url = cfg_blockchain["rpc_url"]
        self.contract_address = Web3.to_checksum_address(cfg_blockchain["contract_address"])
        self.account_address = Web3.to_checksum_address(cfg_blockchain["account_address"])
        self.private_key = cfg_blockchain["private_key"]

        abi_path = cfg_blockchain.get("abi_file", "blockchain/artifacts/contracts/BatchCommit.sol/BatchCommit.json")
        if not os.path.exists(abi_path):
            print(f"⚠️ ABI file not found at {abi_path}. Using minimal ABI.")
            self.abi = [
                {
                    "inputs": [
                        {"internalType": "bytes32", "name": "rootHash", "type": "bytes32"},
                        {"internalType": "uint256", "name": "startTs", "type": "uint256"},
                        {"internalType": "uint256", "name": "endTs", "type": "uint256"},
                        {"internalType": "uint32", "name": "count", "type": "uint32"},
                        {"internalType": "string", "name": "modelVersion", "type": "string"},
                    ],
                    "name": "commitBatch",
                    "outputs": [],
                    "stateMutability": "nonpayable",
                    "type": "function",
                }
            ]
        else:
            with open(abi_path, "r", encoding="utf-8") as f:
                artifact = json.load(f)
                self.abi = artifact["abi"]

        self.w3 = Web3(Web3.HTTPProvider(self.rpc_url))
        if not self.w3.is_connected():
            raise RuntimeError("❌ Could not connect to blockchain RPC at " + self.rpc_url)

        self.contract = self.w3.eth.contract(address=self.contract_address, abi=self.abi)
        print(f"⛓️  Connected to blockchain @ {self.rpc_url}")
        print(f"📄 Contract: {self.contract_address}")

    @staticmethod
    def _sha256_canonical(records: list[dict]) -> bytes:
        # Deterministic JSON then SHA256
        data_str = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(data_str).digest()

    def commit_record_with_meta(self, record_meta: dict, model_tag: str = "RF-v1") -> str:
        """
        Commits a single record's summary to chain.
        - record_meta must include: timestamp_iso, epoch, sensor_id, moteid, roothash_hex
        We pass:
          rootHash = bytes32(roothash)
          startTs = endTs = epoch
          count = 1
          modelVersion = compact JSON string with the extra fields (timestamp, sensor_id, moteid)
        """
        required = ["timestamp_iso", "epoch", "sensor_id", "moteid", "roothash_hex"]
        missing = [k for k in required if k not in record_meta]
        if missing:
            raise ValueError(f"Missing fields for blockchain commit: {missing}")

        root_hash_bytes = bytes.fromhex(record_meta["roothash_hex"][2:] if record_meta["roothash_hex"].startswith("0x") else record_meta["roothash_hex"])
        if len(root_hash_bytes) != 32:
            raise ValueError("roothash must be 32 bytes (hex)")

        # pack additional visible metadata into the string param
        mv_payload = {
            "tag": model_tag,
            "sensor_id": record_meta["sensor_id"],
            "moteid": int(record_meta["moteid"]),
            "timestamp": record_meta["timestamp_iso"],
            "epoch": int(record_meta["epoch"]),
        }
        mv_str = json.dumps(mv_payload, separators=(",", ":"), sort_keys=True)

        nonce = self.w3.eth.get_transaction_count(self.account_address)
        txn = self.contract.functions.commitBatch(
            root_hash_bytes,
            int(record_meta["epoch"]),
            int(record_meta["epoch"]),
            1,
            mv_str
        ).build_transaction({
            "from": self.account_address,
            "nonce": nonce,
            "gas": 300000,
            "gasPrice": self.w3.to_wei("1", "gwei"),
        })
        signed = self.w3.eth.account.sign_transaction(txn, private_key=self.private_key)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        print(f"✅ Blockchain commit confirmed. tx={tx_hash.hex()} | block={receipt.blockNumber}")
        return tx_hash.hex()

    @staticmethod
    def compute_roothash(records: list[dict]) -> str:
        """Convenience: returns 0x-prefixed hex bytes32"""
        h = BlockchainWriter._sha256_canonical(records)
        return "0x" + h.hex()


# -------------------------------
# Off-chain store (MongoDB, encrypted values, lookup by roothash)
# -------------------------------
class OffchainStore:
    def __init__(self, cfg_db: dict):
        self.client = MongoClient(cfg_db["uri"])
        self.db = self.client[cfg_db["database"]]
        self.col = self.db[cfg_db["collection"]]
        self.write_count = 0  # <-- NEW
        # Helpful indexes (optional, won't fail if already exist)
        try:
            self.col.create_index("roothash", unique=False)
            self.col.create_index([("sensor_id", 1), ("epoch", 1)])
        except Exception:
            pass
        print(f"🗄️  MongoDB connected: {cfg_db['uri']} db={cfg_db['database']} col={cfg_db['collection']}")

    def store(self, data: dict | list[dict]):
        if isinstance(data, list):
            if data:
                self.col.insert_many(data)
                self.write_count += len(data)            # <-- NEW
                print(f"💾 MongoDB: inserted {len(data)} docs (total={self.write_count})")
        else:
            self.col.insert_one(data)
            self.write_count += 1                         # <-- NEW
            print(f"💾 MongoDB: inserted 1 doc (total={self.write_count})")

    def get_write_count(self) -> int:                     # <-- NEW
        return self.write_count

# -------------------------------
# Real-time Data Receiver (TLS, multi-port)
# -------------------------------
class RealTimeDataReceiver:
    def __init__(self, ports, cert_file=None, key_file=None, buffer_size=5000):
        self.ports = ports
        self.cert_file = cert_file
        self.key_file = key_file
        self.buffer_size = buffer_size
        self.data_queue = queue.Queue(maxsize=buffer_size)
        self.running = False

    def start_server(self, port):
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        if self.cert_file and self.key_file:
            context.load_cert_chain(certfile=self.cert_file, keyfile=self.key_file)
            print("🔐 Loading cert:", self.cert_file, "key:", self.key_file)

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(('localhost', port))
            sock.listen(5)
            print(f"👂 Listening for IoT data on port {port}")
            while self.running:
                try:
                    client_socket, addr = sock.accept()
                    try:
                        ssock = context.wrap_socket(client_socket, server_side=True)
                        print(f"🔗 TLS connection from {addr} on port {port}")
                        thread = threading.Thread(target=self.handle_client, args=(ssock, addr, port))
                        thread.daemon = True
                        thread.start()
                    except Exception as e:
                        print(f"❌ TLS handshake failed with {addr}: {e}")
                        client_socket.close()
                except Exception as e:
                    print(f"❌ Error on port {port}: {e}")

    def handle_client(self, client_socket, addr, port):
        try:
            buffer = ""
            while self.running:
                data = client_socket.recv(1024)
                if not data:
                    time.sleep(0.05)
                    continue
                buffer += data.decode("utf-8", errors="ignore")
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    try:
                        sensor_data = json.loads(line)
                        if not self.data_queue.full():
                            self.data_queue.put(sensor_data)
                            print(f"📥 Got record from sensor {sensor_data.get('sensor_id')} on port {port}")
                        else:
                            print(f"⚠️ Data queue full, dropping data from {addr}")
                    except json.JSONDecodeError as e:
                        print(f"❌ Invalid JSON from {addr}: {e}")
        except Exception as e:
            print(f"❌ Error handling client {addr}: {e}")
        finally:
            client_socket.close()
            print(f"🔌 Connection from {addr} on port {port} closed")

    def start(self):
        self.running = True
        for port in self.ports:
            t = threading.Thread(target=self.start_server, args=(port,))
            t.daemon = True
            t.start()
        print(f"🚀 Started data receivers on ports: {self.ports}")
        try:
            while self.running:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop()

    def stop(self):
        self.running = False

    def get_data(self, timeout=1):
        try:
            return self.data_queue.get(timeout=timeout)
        except queue.Empty:
            return None


# -------------------------------
# Per-sensor state container
# -------------------------------
class SensorState:
    def __init__(self, sensor_id: str, trend_window_size: int):
        self.sensor_id = sensor_id
        self.in_anomaly_sequence = False
        self.normal_segment_start = None
        self.normal_segment_data = []
        self.trend_window_size = trend_window_size
        self.processed_data = []
        self.blockchain_data = []
        self.last_anomaly_commit_epoch = None  # NEW



# -------------------------------
# Enhanced IoT Data Processor (Real-time, per-sensor, encrypted Mongo)
# -------------------------------
class EnhancedIoTDataProcessor:
    def __init__(self, config: dict):
        # Config / Clients
        self.config = config
        self.bc = BlockchainWriter(config["blockchain"])
        self.db = OffchainStore(config["offchain_db"])
        self.signer = Signer(config.get("security", {}).get("private_key_path"))
        self.encryptor = Encryptor(config.get("security", {}).get("encryption_key"))

        # ML inits
        self.models_loaded = False
        self.rf_model = None
        self.scaler = None
        self.trend_scaler = MinMaxScaler(feature_range=(0, 1))
        self.trend_window_size = config.get("trend_window_size", 20)

        # 🔹 New knob: anomaly cooldown in epochs
        self.anomaly_cooldown_epochs = config.get("anomaly_cooldown_epochs", 120)

        # Paths
        self.model_path = "models/random_forest_model.joblib"
        self.scaler_path = "models/scaler.joblib"

        # Global intake logs
        self.received_data = []

        # Per-sensor states
        self.sensors: dict[str, SensorState] = {}

        # Load models
        self.load_models()

        # Receiver
        ports = config.get("receiver_ports", [5000, 5001, 5002, 5003, 5004])
        cert_file = config.get("security", {}).get("server_cert_path")
        key_file = config.get("security", {}).get("server_key_path")
        self.receiver = RealTimeDataReceiver(ports, cert_file, key_file)


    # ---------- Models ----------
    def load_models(self):
        print("📦 Loading trained models...")
        try:
            self.rf_model = joblib.load(self.model_path)
            self.scaler = joblib.load(self.scaler_path)
            self.models_loaded = True
            print("✅ Random Forest model & scaler loaded")
        except Exception as e:
            print(f"❌ Error loading models: {e}")
            self.models_loaded = False

    def build_trend_lstm(self):
        model = Sequential([
            LSTM(32, return_sequences=True, input_shape=(self.trend_window_size, 4)),
            LSTM(16),
            Dense(4),
        ])
        model.compile(optimizer="adam", loss="mse")
        return model

    # ---------- Utilities ----------
    @staticmethod
    def _ensure_min_fields(record: dict):
        # populate standard fields if missing
        now = datetime.utcnow()
        record.setdefault("timestamp", now.isoformat())
        record.setdefault("epoch", int(now.timestamp()))
        record.setdefault("moteid", 1)
        record.setdefault("sensor_id", "unknown")
        return record

    def _get_state(self, sensor_id: str) -> SensorState:
        if sensor_id not in self.sensors:
            self.sensors[sensor_id] = SensorState(sensor_id, self.trend_window_size)
        return self.sensors[sensor_id]

    # ---------- Real-time Processing (per sensor) ----------
    def process_single_record(self, record):
        """Process a single incoming record in real-time (per-sensor isolation)"""
        if not self.models_loaded:
            print("❌ Models not loaded, skipping processing")
            return

        record = self._ensure_min_fields(record)
        sensor_id = str(record.get("sensor_id", "unknown"))
        state = self._get_state(sensor_id)

        # Prepare features for prediction
        feature_values = [
            record.get("moteid", 1),
            record.get("temperature", 0.0),
            record.get("humidity", 0.0),
            record.get("light", 0.0),
            record.get("voltage", 0.0)
        ]
        X = np.array([feature_values])
        X_scaled = self.scaler.transform(X)
        rf_prediction = int(self.rf_model.predict(X_scaled)[0])

        # Annotate
        record["rf_prediction"] = rf_prediction
        record["rf_status"] = "anomaly" if rf_prediction == 1 else "normal"
        record["processed_time"] = datetime.utcnow().isoformat()

        state.processed_data.append(record)

        # Per-sensor anomaly/normal logic
                # Per-sensor anomaly/normal logic
        if rf_prediction == 1:
            # anomaly
            if state.normal_segment_start is not None and len(state.normal_segment_data) > 0:
                self._process_normal_segment(sensor_id)
                state.normal_segment_start = None
                state.normal_segment_data = []

            allow_commit = True
            cur_ep = int(record.get("epoch", 0))  # assume epoch is in record
            if state.last_anomaly_commit_epoch is not None:
                if cur_ep - state.last_anomaly_commit_epoch < self.anomaly_cooldown_epochs:
                    allow_commit = False

            if not state.in_anomaly_sequence and allow_commit:
                self._store_single(sensor_id, record, "anomaly", "RF_first_anomaly")
                print(f"🚨 [{sensor_id}] First anomaly @ {record.get('timestamp')} → committed")
                state.in_anomaly_sequence = True
                state.last_anomaly_commit_epoch = cur_ep
            else:
                print(f"⏭️  [{sensor_id}] Anomaly skipped (cooldown or consecutive) @ {record.get('timestamp')}")

        else:
            # normal
            if state.in_anomaly_sequence:
                state.in_anomaly_sequence = False
                state.normal_segment_start = len(state.processed_data) - 1
                print(f"✅ [{sensor_id}] Normal resumed @ {record.get('timestamp')} → start trend window")

            if state.normal_segment_start is None:
                state.normal_segment_start = len(state.processed_data) - 1

            state.normal_segment_data.append(record)
    
    def _cap_indices(self, idxs, max_points=3):
        if not idxs:
            return idxs
        if len(idxs) <= max_points:
            return idxs
        # keep first, last, and spread the rest
        keep = [idxs[0], idxs[-1]]
        if max_points > 2:
            step = max(1, (len(idxs) - 2) // (max_points - 2))
            mid = idxs[1:-1:step][:max(0, max_points - 2)]
            keep.extend(mid)
        return sorted(set(keep))


    def _process_normal_segment(self, sensor_id: str):
        """Process a segment of normal data for trend analysis (per sensor)"""
        state = self._get_state(sensor_id)
        # AFTER (write only endpoints)
        if len(state.normal_segment_data) < self.trend_window_size:
            seg = state.normal_segment_data
            if len(seg) == 1:
                self._store_single(sensor_id, seg[0], "normal", "trend_normal_endpoint")
            else:
                self._store_single(sensor_id, seg[0], "normal", "trend_normal_endpoint_start")
                self._store_single(sensor_id, seg[-1], "normal", "trend_normal_endpoint_end")
            return


        trend_features = ["temperature", "humidity", "light", "voltage"]
        arr = []
        for rec in state.normal_segment_data:
            arr.append([float(rec.get(f, 0.0)) for f in trend_features])
        data = np.array(arr)

        try:
            idxs = self.extract_trend_points(data, 0, len(data))
            idxs = self._cap_indices(idxs, max_points=3)  # <= add this
            for idx in idxs:
                if idx < len(state.normal_segment_data):
                    rec = state.normal_segment_data[idx]
                    self._store_single(sensor_id, rec, "normal", "trend_normal")
        except Exception as e:
            print(f"⚠️ [{sensor_id}] Trend extraction failed: {e}")
            for rec in state.normal_segment_data:
                self._store_single(sensor_id, rec, "normal", "trend_normal_fallback")

    def extract_trend_points(self, data, start_idx, end_idx):
        """Extract trend points from data segment"""
        if end_idx - start_idx < self.trend_window_size:
            return [start_idx, end_idx - 1] if end_idx > start_idx else []

        try:
            scaled = self.trend_scaler.fit_transform(data[start_idx:end_idx])
            X, y = [], []
            for i in range(len(scaled) - self.trend_window_size):
                X.append(scaled[i:i + self.trend_window_size])
                y.append(scaled[i + self.trend_window_size])

            if len(X) < 10:
                return [start_idx, end_idx - 1]

            X, y = np.array(X), np.array(y)
            trend_model = self.build_trend_lstm()
            trend_model.fit(X, y, epochs=5, batch_size=min(32, len(X)), verbose=0)
            pred = trend_model.predict(X, verbose=0)
            pred = self.trend_scaler.inverse_transform(pred)
            actual = self.trend_scaler.inverse_transform(y)
            errors = np.mean(np.abs(pred - actual), axis=1)

            peaks = []
            avg = np.mean(errors)
            for i in range(1, len(errors) - 1):
                if errors[i] > errors[i-1] and errors[i] > errors[i+1] and errors[i] > avg:
                    peaks.append(i)

            trend_indices = [start_idx + self.trend_window_size + p for p in peaks]
            if start_idx not in trend_indices:
                trend_indices.insert(0, start_idx)
            if (end_idx - 1) not in trend_indices:
                trend_indices.append(end_idx - 1)
            return sorted(set(trend_indices))
        except Exception as e:
            print(f"⚠️ Trend extraction failed: {e}")
            return [start_idx, end_idx - 1]

    # ---------- Storage helpers (BC + Mongo + encryption + signing) ----------
    def _sign_record(self, record: dict) -> str | None:
        payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        return self.signer.sign(payload)

    def _prepare_roothash(self, storage_record: dict) -> str:
        """
        Compute a canonical root hash for exactly this record (or a batch later).
        We include: timestamp, epoch, sensor_id, moteid, and raw sensor values
        so the same roothash drives Mongo lookup.
        """
        canonical_list = [storage_record]  # batch of one
        return self.bc.compute_roothash(canonical_list)

    def _encrypt_sensor_values(self, record: dict) -> dict:
        """
        Encrypt only the sensor values; return ciphertext dict.
        """
        values = {
            "temperature": float(record.get("temperature", 0)),
            "humidity": float(record.get("humidity", 0)),
            "light": float(record.get("light", 0)),
            "voltage": float(record.get("voltage", 0)),
        }
        aad = f"{record.get('sensor_id','unknown')}|{record.get('epoch',0)}".encode()
        return self.encryptor.encrypt_json(values, aad=aad)

    def _store_single(self, sensor_id: str, record: dict, status: str, source: str):
        """
        Store a single record: 
        - Blockchain: commit with (rootHash + modelVersion JSON that includes timestamp, sensor_id, epoch, moteid)
        - MongoDB: store encrypted values; lookups by roothash
        """
        # Build storage record (plaintext working copy for hash + signing)
        ts_iso = record.get("timestamp") or datetime.utcnow().isoformat()
        storage_record = {
            "timestamp": ts_iso,
            "date": record.get("date", ""),
            "time": record.get("time", ""),
            "epoch": int(record.get("epoch", 0)),
            "moteid": int(record.get("moteid", 1)),
            "sensor_id": sensor_id,
            "temperature": float(record.get("temperature", 0)),
            "humidity": float(record.get("humidity", 0)),
            "light": float(record.get("light", 0)),
            "voltage": float(record.get("voltage", 0)),
            "status": status,
            "source": source,
        }

        # Root hash for this single-record "batch"
        roothash_hex = self._prepare_roothash({
            # Hash only the minimal canonical view (no signatures)
            "timestamp": storage_record["timestamp"],
            "epoch": storage_record["epoch"],
            "sensor_id": storage_record["sensor_id"],
            "moteid": storage_record["moteid"],
            "temperature": storage_record["temperature"],
            "humidity": storage_record["humidity"],
            "light": storage_record["light"],
            "voltage": storage_record["voltage"],
            "status": storage_record["status"],
            "source": storage_record["source"],
        })

        # Blockchain commit (timestamp, sensor_id, epoch, moteid carried in modelVersion JSON)
        tx = self.bc.commit_record_with_meta(
            {
                "timestamp_iso": storage_record["timestamp"],
                "epoch": storage_record["epoch"],
                "sensor_id": storage_record["sensor_id"],
                "moteid": storage_record["moteid"],
                "roothash_hex": roothash_hex,
            },
            model_tag="RF-v1"
        )

        # MongoDB: encrypted sensor values only; metadata + roothash stay plaintext for lookup
        enc = self._encrypt_sensor_values(storage_record)
        mongo_doc = {
            "roothash": roothash_hex,
            "tx_hash": tx,
            "sensor_id": storage_record["sensor_id"],
            "moteid": storage_record["moteid"],
            "epoch": storage_record["epoch"],
            "timestamp": storage_record["timestamp"],
            "status": status,
            "source": source,
            "rf_prediction": int(record.get("rf_prediction", 0)),
            "fields_encrypted": ["temperature", "humidity", "light", "voltage"],
            "enc": enc,   # AES-GCM blob: nonce/ciphertext/tag (base64)
        }

        # (Optional) attach off-chain signature for integrity of plaintext metadata
        sig = self._sign_record({
            k: mongo_doc[k] for k in ["roothash", "sensor_id", "moteid", "epoch", "timestamp", "status", "source", "rf_prediction"]
        })
        if sig:
            mongo_doc["signature"] = sig

        self.db.store(mongo_doc)

        # Per-sensor log
        st = self._get_state(sensor_id)
        st.blockchain_data.append({
            "roothash": roothash_hex,
            "tx_hash": tx,
            "epoch": storage_record["epoch"],
            "sensor_id": sensor_id,
            "moteid": storage_record["moteid"],
            "status": status,
            "timestamp": storage_record["timestamp"],
        })
        print(f"💾 [{sensor_id}] Stored {status} (roothash={roothash_hex})")

    # ---------- Real-time Runner ----------
    def run_realtime(self):
        if not self.models_loaded:
            print("❌ Cannot proceed: models not loaded")
            return False

        print("\n" + "="*70)
        print("🚀 REAL-TIME IoT DATA PROCESSING (PER-SENSOR) & BLOCKCHAIN PIPELINE")
        print("="*70)

        # Start the data receiver
        receiver_thread = threading.Thread(target=self.receiver.start)
        receiver_thread.daemon = True
        receiver_thread.start()

        print("🔄 Starting real-time processing loop... (Ctrl+C to stop)")

        try:
            while True:
                data = self.receiver.get_data(timeout=1)
                if data:
                    sid = str(data.get('sensor_id', 'unknown'))
                    self.received_data.append(data)
                    print(f"📥 Received data from sensor {sid}")
                    self.process_single_record(data)

                # Periodically flush normal segments per sensor
                for sid, state in list(self.sensors.items()):
                    if state.normal_segment_start is not None and len(state.normal_segment_data) >= 10:
                        # every 10 normals, extract trend points
                        self._process_normal_segment(sid)
                        state.normal_segment_start = None
                        state.normal_segment_data = []

                time.sleep(0.05)

        except KeyboardInterrupt:
            print("\n🛑 Stopping real-time processing...")

            # 🔹 Flush remaining normal segments before shutdown
            for sid, st in self.sensors.items():
                if st.normal_segment_data:   # if there are pending normals
                    self._process_normal_segment(sid)
                    print(f"📦 Flushed trailing normal segment for sensor {sid}")
                    st.normal_segment_start = None
                    st.normal_segment_data = []

            # Finalize outputs
            self.save_results()
            self.generate_enhanced_report()
            self.receiver.stop()

            # Summary
            total_bc = sum(len(st.blockchain_data) for st in self.sensors.values())
            total_proc = sum(len(st.processed_data) for st in self.sensors.values())
            total_mongo = self.db.get_write_count()

            print("\n✅ Real-time pipeline completed.")
            print(f"   - Records received: {len(self.received_data)}")
            print(f"   - Records processed: {total_proc}")
            print(f"   - Blockchain writes: {total_bc}")
            print(f"   - MongoDB writes:    {total_mongo}")
            return True


    # ---------- Reporting ----------
    def save_results(self):
        try:
            # Save raw intake
            if self.received_data:
                os.makedirs("pipeline", exist_ok=True)
                pd.DataFrame(self.received_data).to_csv("pipeline/intermediate_received.csv", index=False)
                print(f"📝 Saved pipeline/intermediate_received.csv ({len(self.received_data)} rows)")

            # Save per-sensor processed snapshots
            all_proc = []
            all_bc = []
            for sid, st in self.sensors.items():
                all_proc.extend(st.processed_data)
                all_bc.extend(st.blockchain_data)

            if all_proc:
                pd.DataFrame(all_proc).to_csv("pipeline/intermediate_processed.csv", index=False)
                print(f"📝 Saved pipeline/intermediate_processed.csv ({len(all_proc)} rows)")

            if all_bc:
                pd.DataFrame(all_bc).to_csv("pipeline/blockchain.csv", index=False)
                print(f"⛓️  Saved pipeline/blockchain.csv ({len(all_bc)} rows)")
        except Exception as e:
            print(f"❌ Save error: {e}")

    def generate_enhanced_report(self):
        """
        Build a multi-page PDF report:
          - Cover with totals + "what-if no processing"
          - Global charts: received vs stored, reduction, anomaly share
          - Per-sensor pages: stats + time-series with anomaly & commit markers
          - Final comparison page (baseline vs actual)
        """
        import matplotlib
        matplotlib.use("Agg")  # non-interactive backend
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages

        try:
            original_total = len(self.received_data)
            if original_total == 0:
                print("⚠️ No data received, skipping report")
                return

            # Gather processed & committed
            all_proc = []
            all_bc = []
            for st in self.sensors.values():
                all_proc.extend(st.processed_data)
                all_bc.extend(st.blockchain_data)

            rf_anomalies = sum(1 for r in all_proc if r.get("rf_prediction", 0) == 1)
            rf_normal = len(all_proc) - rf_anomalies

            blockchain_total = len(all_bc)
            bc_anom = sum(1 for r in all_bc if r.get("status") == "anomaly")
            bc_norm = blockchain_total - bc_anom

            data_reduction = ((original_total - blockchain_total) / original_total * 100) if original_total > 0 else 0.0

            # What-if baseline: store everything (both to chain & db)
            baseline_blockchain = original_total
            baseline_mongo = original_total
            actual_mongo = self.db.get_write_count()

            os.makedirs("pipeline", exist_ok=True)
            report_path = "pipeline/report_real_time.pdf"

            with PdfPages(report_path) as pdf:
                # 1) Cover page
                fig = plt.figure(figsize=(11.69, 8.27))  # A4 landscape in inches
                fig.suptitle("Real-time IoT Processing Report (Per-Sensor)", fontsize=18, y=0.98)

                lines = [
                    f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                    "",
                    f"ORIGINAL DATA:",
                    f"  - Total records received: {original_total:,}",
                    "",
                    f"RANDOM FOREST:",
                    f"  - Detected anomalies: {rf_anomalies:,} ({(rf_anomalies/len(all_proc)*100 if all_proc else 0):.1f}%)",
                    f"  - Detected normal:  {rf_normal:,} ({(rf_normal/len(all_proc)*100 if all_proc else 0):.1f}%)",
                    "",
                    f"BLOCKCHAIN STORAGE:",
                    f"  - Total stored: {blockchain_total:,}",
                    f"  - Anomaly stored: {bc_anom:,}",
                    f"  - Normal/Trend stored: {bc_norm:,}",
                    "",
                    f"MONGODB:",
                    f"  - Total writes: {actual_mongo:,}",
                    "",
                    f"EFFICIENCY:",
                    f"  - Data reduction vs raw: {data_reduction:.1f}%",
                    "",
                    f"WHAT-IF (No Processing):",
                    f"  - Would have stored (blockchain): {baseline_blockchain:,}",
                    f"  - Would have written (MongoDB):  {baseline_mongo:,}",
                    f"  - Saved blockchain txs: {baseline_blockchain - blockchain_total:,}",
                    f"  - Saved MongoDB writes: {baseline_mongo - actual_mongo:,}",
                ]
                fig.text(0.06, 0.92, "\n".join(lines), fontsize=12, va="top")
                pdf.savefig(fig)
                plt.close(fig)

                # 2) Global charts
                # 2a) Received vs Stored bars
                fig = plt.figure(figsize=(11.69, 8.27))
                ax = fig.add_subplot(111)
                categories = ["Received", "Stored (BC)"]
                values = [original_total, blockchain_total]
                ax.bar(categories, values)
                ax.set_title("Records: Received vs Stored on Blockchain")
                ax.set_ylabel("Count")
                for i, v in enumerate(values):
                    ax.text(i, v, f"{v:,}", ha="center", va="bottom")
                pdf.savefig(fig)
                plt.close(fig)

                # 2b) Reduction pie
                fig = plt.figure(figsize=(11.69, 8.27))
                ax = fig.add_subplot(111)
                reduced = max(original_total - blockchain_total, 0)
                ax.pie([blockchain_total, reduced], labels=["Stored", "Saved"], autopct="%1.1f%%", startangle=90)
                ax.set_title("Storage Reduction Share")
                pdf.savefig(fig)
                plt.close(fig)

                # 3) Per-sensor pages
                # Build a dict sensor_id -> (processed list, bc list)
                sensors = sorted(self.sensors.keys())
                for sid in sensors:
                    st = self.sensors[sid]
                    proc = st.processed_data
                    bc = st.blockchain_data

                    # Basic stats
                    total = len(proc)
                    anoms = sum(1 for r in proc if r.get("rf_prediction", 0) == 1)
                    norms = total - anoms
                    commits = len(bc)

                    # Page 1 for this sensor: stats + anomaly timeline
                    fig = plt.figure(figsize=(11.69, 8.27))
                    fig.suptitle(f"Sensor {sid} — Summary", fontsize=16)

                    top_text = [
                        f"Records processed: {total:,}",
                        f"Anomalies (RF):   {anoms:,}  ({(anoms/total*100 if total else 0):.1f}%)",
                        f"Normals (RF):     {norms:,}",
                        f"Blockchain commits: {commits:,}",
                    ]
                    fig.text(0.06, 0.92, "\n".join(top_text), fontsize=12, va="top")

                    # Build time series for flags
                    try:
                        # x-axis: epoch if present, else index
                        xs = [int(r.get("epoch", i)) for i, r in enumerate(proc)]
                        ys_anom = [1 if r.get("rf_prediction", 0) == 1 else 0 for r in proc]
                        ax = fig.add_subplot(111)
                        ax.plot(xs, ys_anom, drawstyle="steps-mid")
                        ax.set_title("Anomaly Timeline (1 = anomaly, 0 = normal)")
                        ax.set_ylabel("Anomaly Flag")
                        ax.set_xlabel("Epoch (or index)")
                        # Mark commits
                        commit_x = [int(r.get("epoch", 0)) for r in bc]
                        commit_y = [1.05] * len(commit_x)
                        if commit_x:
                            ax.scatter(commit_x, commit_y, marker="x")
                            for cx in commit_x:
                                ax.text(cx, 1.06, "commit", rotation=90, fontsize=8, ha="center", va="bottom")
                    except Exception:
                        pass

                    pdf.savefig(fig)
                    plt.close(fig)

                    # Page 2 for this sensor: value time-series
                    if proc:
                        features = ["temperature", "humidity", "light", "voltage"]
                        xs = [int(r.get("epoch", i)) for i, r in enumerate(proc)]
                        for feat in features:
                            fig = plt.figure(figsize=(11.69, 8.27))
                            ax = fig.add_subplot(111)
                            ys = [float(r.get(feat, 0.0)) for r in proc]
                            ax.plot(xs, ys)
                            ax.set_title(f"Sensor {sid} — {feat} over time")
                            ax.set_xlabel("Epoch (or index)")
                            ax.set_ylabel(feat)
                            # Mark anomalies
                            anom_x = [x for x, r in zip(xs, proc) if r.get("rf_prediction", 0) == 1]
                            anom_y = [y for y, r in zip(ys, proc) if r.get("rf_prediction", 0) == 1]
                            if anom_x:
                                ax.scatter(anom_x, anom_y, marker="o")
                            # Mark commits
                            commit_x = [int(r.get("epoch", 0)) for r in bc]
                            if commit_x:
                                commit_y = []
                                # choose y by interpolating nearest
                                idx_map = {x:i for i,x in enumerate(xs)}
                                for cx in commit_x:
                                    i = idx_map.get(cx, None)
                                    commit_y.append(ys[i] if i is not None else (ys[-1] if ys else 0))
                                ax.scatter(commit_x, commit_y, marker="x")
                            pdf.savefig(fig)
                            plt.close(fig)

                # 4) Final comparison: baseline vs actual (blockchain + mongo)
                fig = plt.figure(figsize=(11.69, 8.27))
                ax = fig.add_subplot(111)
                labels = ["Blockchain", "MongoDB"]
                actuals = [blockchain_total, actual_mongo]
                baselines = [baseline_blockchain, baseline_mongo]
                x = np.arange(len(labels))
                width = 0.35
                ax.bar(x - width/2, baselines, width, label="What-if (no processing)")
                ax.bar(x + width/2, actuals, width, label="Actual")
                ax.set_title("What-if vs Actual Writes")
                ax.set_xticks(x, labels)
                ax.set_ylabel("Count")
                ax.legend()
                for i, (b, a) in enumerate(zip(baselines, actuals)):
                    ax.text(i - width/2, b, f"{b:,}", ha="center", va="bottom")
                    ax.text(i + width/2, a, f"{a:,}", ha="center", va="bottom")
                pdf.savefig(fig)
                plt.close(fig)

            # Also keep the plain-text summary (your original)
            os.makedirs("pipeline", exist_ok=True)
            report_txt = f"""
Real-time IoT Processing Report (Per-Sensor)
============================================
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

ORIGINAL DATA:
- Total records received: {original_total:,}

RANDOM FOREST:
- Detected anomalies: {rf_anomalies:,} ({(rf_anomalies/len(all_proc)*100 if all_proc else 0):.1f}%)
- Detected normal: {rf_normal:,} ({(rf_normal/len(all_proc)*100 if all_proc else 0):.1f}%)

BLOCKCHAIN STORAGE:
- Total stored: {blockchain_total:,}
- Anomaly stored: {bc_anom:,}
- Normal/Trend points stored: {bc_norm:,}

MONGODB:
- Total writes: {actual_mongo:,}

EFFICIENCY:
- Data reduction: {data_reduction:.1f}%

WHAT-IF (No Processing):
- Would have stored (blockchain): {baseline_blockchain:,}
- Would have written (MongoDB):  {baseline_mongo:,}
- Saved blockchain txs: {baseline_blockchain - blockchain_total:,}
- Saved MongoDB writes: {baseline_mongo - actual_mongo:,}
"""
            with open("pipeline/real_time_processing_report.txt", "w", encoding="utf-8") as f:
                f.write(report_txt)

            print(f"📄 Saved PDF report: {report_path}")
            print(f"📄 Saved text report: pipeline/real_time_processing_report.txt")

        except Exception as e:
            print(f"⚠️ Report generation failed: {e}")


# -------------------------------
# main
# -------------------------------
if __name__ == "__main__":
    cfg = load_config("config.yaml")
    processor = EnhancedIoTDataProcessor(cfg)

    mode = input("Select processing mode (1: Real-time, 2: CSV batch): ").strip()
    if mode == "1":
        ok = processor.run_realtime()
    else:
        print("⚠️ CSV batch processing not implemented in this version")
        ok = False

    if not ok:
        raise SystemExit(1)
