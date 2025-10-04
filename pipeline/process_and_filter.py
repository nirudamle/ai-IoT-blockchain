# ================================
# process_and_filter.py  (ENHANCED WITH IMPROVED RF & LSTM LOGIC)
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
import requests
import traceback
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
        ciphertext, tag = ct[:-16], ct[-16:]
        return {
            "nonce": base64.b64encode(nonce).decode(),
            "ciphertext": base64.b64encode(ciphertext).decode(),
            "tag": base64.b64encode(tag).decode(),
        }


# -------------------------------
# Blockchain writer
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
        data_str = json.dumps(records, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(data_str).digest()

    def commit_record_with_meta(self, record_meta: dict, model_tag: str = "RF-v1") -> str:
        required = ["timestamp_iso", "epoch", "sensor_id", "moteid", "roothash_hex"]
        missing = [k for k in required if k not in record_meta]
        if missing:
            raise ValueError(f"Missing fields for blockchain commit: {missing}")

        root_hash_bytes = bytes.fromhex(record_meta["roothash_hex"][2:] if record_meta["roothash_hex"].startswith("0x") else record_meta["roothash_hex"])
        if len(root_hash_bytes) != 32:
            raise ValueError("roothash must be 32 bytes (hex)")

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
        h = BlockchainWriter._sha256_canonical(records)
        return "0x" + h.hex()


# -------------------------------
# Off-chain store (MongoDB, encrypted values)
# -------------------------------
# In OffchainStore class, modify the store method:

class OffchainStore:
    def __init__(self, cfg_db: dict):
        self.client = MongoClient(cfg_db["uri"])
        self.db = self.client[cfg_db["database"]]
        self.col = self.db[cfg_db["collection"]]
        self.write_count = 0
        try:
            self.col.create_index("roothash", unique=False)
            self.col.create_index([("sensor_id", 1), ("epoch", 1)])
        except Exception:
            pass
        print(f"🗄️  MongoDB connected: {cfg_db['uri']} db={cfg_db['database']} col={cfg_db['collection']}")

    def store(self, data: dict | list[dict]):
        try:
            # DEBUG: Add this logging
            print(f"🔍 DEBUG: About to store document with keys: {list(data.keys()) if isinstance(data, dict) else 'list of docs'}")
            print(f"🔍 DEBUG: Document contains 'enc' field: {'enc' in data if isinstance(data, dict) else 'N/A'}")
            
            if isinstance(data, list):
                if data:
                    result = self.col.insert_many(data)
                    self.write_count += len(result.inserted_ids)
                    print(f"💾 MongoDB: inserted {len(result.inserted_ids)} docs (total={self.write_count})")
                    
                    # DEBUG: Log the inserted IDs
                    print(f"🔍 DEBUG: Inserted IDs: {result.inserted_ids}")
            else:
                result = self.col.insert_one(data)
                self.write_count += 1
                print(f"💾 MongoDB: inserted 1 doc (total={self.write_count})")
                
                # DEBUG: Log the inserted ID
                print(f"🔍 DEBUG: Inserted ID: {result.inserted_id}")
        except Exception as e:
            print(f"❌ MongoDB store error: {e}")
            raise

    def get_write_count(self) -> int:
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


# -------------------------------
# Enhanced IoT Data Processor (IMPROVED RF & LSTM LOGIC)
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
        self.trend_window_size = config.get("trend_window_size", 5)  # Changed to 5 for better performance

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
        """Build LSTM model for trend extraction (IMPROVED VERSION)"""
        model = Sequential([
            LSTM(32, return_sequences=True, input_shape=(self.trend_window_size, 4)),
            LSTM(16),
            Dense(4)
        ])
        model.compile(optimizer='adam', loss='mse')
        return model

    # ---------- Utilities ----------
    @staticmethod
    def _ensure_min_fields(record: dict):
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

    # ---------- IMPROVED Random Forest Anomaly Detection ----------
    def process_single_record(self, record):
        """Process a single incoming record with IMPROVED RF logic"""
        if not self.models_loaded:
            print("❌ Models not loaded, skipping processing")
            return

        record = self._ensure_min_fields(record)
        sensor_id = str(record.get("sensor_id", "unknown"))
        state = self._get_state(sensor_id)

        # IMPROVED: Prepare features exactly as in your working model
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

        # IMPROVED: Anomaly/normal logic from your working code
        if rf_prediction == 1:
            # Anomaly detected
            # Process any pending normal segment before handling anomaly
            if state.normal_segment_start is not None and len(state.normal_segment_data) > 0:
                self._process_normal_segment(sensor_id)
                state.normal_segment_start = None
                state.normal_segment_data = []

            # Store ONLY the first anomaly in sequence
            if not state.in_anomaly_sequence:
                self._store_single(sensor_id, record, "anomaly", "RF_first_anomaly")
                print(f"🚨 [{sensor_id}] First anomaly @ {record.get('timestamp')} → committed")
                state.in_anomaly_sequence = True
            else:
                # Skip consecutive anomalies
                print(f"⏭️  [{sensor_id}] Consecutive anomaly skipped @ {record.get('timestamp')}")

        else:
            # Normal data
            if state.in_anomaly_sequence:
                # End of anomaly sequence, start new normal segment
                state.in_anomaly_sequence = False
                state.normal_segment_start = len(state.processed_data) - 1
                print(f"✅ [{sensor_id}] Normal resumed @ {record.get('timestamp')} → start trend window")

            if state.normal_segment_start is None:
                state.normal_segment_start = len(state.processed_data) - 1

            state.normal_segment_data.append(record)

    # ---------- IMPROVED LSTM Trend Extraction ----------
    def _process_normal_segment(self, sensor_id: str):
        """Process normal segment with IMPROVED LSTM trend detection"""
        state = self._get_state(sensor_id)
        
        # Handle small segments - store endpoints
        if len(state.normal_segment_data) < self.trend_window_size:
            seg = state.normal_segment_data
            if len(seg) == 1:
                self._store_single(sensor_id, seg[0], "normal", "trend_normal_endpoint")
            elif len(seg) > 1:
                self._store_single(sensor_id, seg[0], "normal", "trend_normal_endpoint_start")
                self._store_single(sensor_id, seg[-1], "normal", "trend_normal_endpoint_end")
            return

        # IMPROVED: Use your working trend extraction logic
        trend_features = ["temperature", "humidity", "light", "voltage"]
        arr = []
        for rec in state.normal_segment_data:
            arr.append([float(rec.get(f, 0.0)) for f in trend_features])
        data = np.array(arr)

        try:
            # Extract trend points using IMPROVED method
            trend_indices = self.extract_trend_points(data, 0, len(data))
            
            # Store trend points
            for idx in trend_indices:
                if idx < len(state.normal_segment_data):
                    rec = state.normal_segment_data[idx]
                    self._store_single(sensor_id, rec, "normal", "trend_normal")
                    
        except Exception as e:
            print(f"⚠️ [{sensor_id}] Trend extraction failed: {e}")
            # Fallback: store all as normal
            for rec in state.normal_segment_data:
                self._store_single(sensor_id, rec, "normal", "trend_normal_fallback")

    def extract_trend_points(self, data, start_idx, end_idx):
        """IMPROVED trend point extraction with dynamic LSTM"""
        if end_idx - start_idx < self.trend_window_size:
            return [start_idx, end_idx - 1] if end_idx > start_idx else []

        try:
            # Prepare sequences
            segment_data = data[start_idx:end_idx]
            scaled_segment = self.trend_scaler.fit_transform(segment_data)
            
            X, y = [], []
            for i in range(len(scaled_segment) - self.trend_window_size):
                X.append(scaled_segment[i:i + self.trend_window_size])
                y.append(scaled_segment[i + self.trend_window_size])

            if len(X) < 10:  # Need minimum data
                return [start_idx, end_idx - 1]

            X, y = np.array(X), np.array(y)
            
            # Build and train LSTM dynamically
            trend_model = self.build_trend_lstm()
            trend_model.fit(X, y, epochs=5, batch_size=min(32, len(X)), verbose=0)
            
            # Predict and calculate errors
            predicted = trend_model.predict(X, verbose=0)
            predicted = self.trend_scaler.inverse_transform(predicted)
            actual = self.trend_scaler.inverse_transform(y)
            
            errors = np.mean(np.abs(predicted - actual), axis=1)
            
            # Find peaks in error (these are trend points)
            peaks = []
            avg_error = np.mean(errors)
            for i in range(1, len(errors) - 1):
                if errors[i] > errors[i-1] and errors[i] > errors[i+1] and errors[i] > avg_error:
                    peaks.append(i)

            # Convert to original indices
            trend_indices = [start_idx + self.trend_window_size + p for p in peaks]
            
            # Always include start and end
            if start_idx not in trend_indices:
                trend_indices.insert(0, start_idx)
            if (end_idx - 1) not in trend_indices:
                trend_indices.append(end_idx - 1)
                
            return sorted(set(trend_indices))
            
        except Exception as e:
            print(f"⚠️ Trend extraction failed: {e}")
            return [start_idx, end_idx - 1]

    # ---------- Storage helpers ----------
    def _sign_record(self, record: dict) -> str | None:
        payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        return self.signer.sign(payload)

    def _prepare_roothash(self, storage_record: dict) -> str:
        canonical_list = [storage_record]
        return self.bc.compute_roothash(canonical_list)

    def _encrypt_sensor_values(self, record: dict) -> dict:
        values = {
            "temperature": float(record.get("temperature", 0)),
            "humidity": float(record.get("humidity", 0)),
            "light": float(record.get("light", 0)),
            "voltage": float(record.get("voltage", 0)),
        }
        aad = f"{record.get('sensor_id','unknown')}|{record.get('epoch',0)}".encode()
        return self.encryptor.encrypt_json(values, aad=aad)

    def _store_single(self, sensor_id: str, record: dict, status: str, source: str):
      
        """Store a single record to blockchain and encrypted MongoDB only"""
        try:
            # ---- 1. Prepare record ----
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

            # ---- 2. Prepare root hash ----
            roothash_hex = self._prepare_roothash({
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

            # ---- 3. Commit to blockchain ----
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

            # ---- 4. Store encrypted record in MongoDB ----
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
                "enc": enc,
                "stored_at": datetime.utcnow().isoformat(),  # Add storage timestamp
            }

            sig = self._sign_record({
                k: mongo_doc[k] for k in [
                    "roothash", "sensor_id", "moteid", "epoch",
                    "timestamp", "status", "source", "rf_prediction"
                ]
            })
            if sig:
                mongo_doc["signature"] = sig

            # Store ONLY in MongoDB (encrypted)
            try:
                self.db.store(mongo_doc)
                print(f"✅ Encrypted MongoDB write confirmed for sensor {sensor_id}")
            except Exception as mongo_error:
                print(f"❌ MongoDB write failed: {mongo_error}")
                return

            # ---- 5. Push to Node backend for REAL-TIME FRONTEND UPDATES ONLY ----
            try:
                # Sensor data → Node (for real-time display ONLY - no storage)
                sensor_payload = {
                    "sensor_id": storage_record["sensor_id"],
                    "epoch": storage_record["epoch"],
                    "moteid": storage_record["moteid"],
                    "temperature": storage_record["temperature"],
                    "humidity": storage_record["humidity"],
                    "light": storage_record["light"],
                    "voltage": storage_record["voltage"],
                    "status": status,
                    "timestamp": storage_record["timestamp"],
                    "rf_prediction": int(record.get("rf_prediction", 0)),
                    "source": source,
                    "roothash": roothash_hex,  # Include for frontend correlation
                    "tx_hash": tx,  # Include for frontend correlation
                }
                
                # Send to backend API (real-time only, no storage)
                response = requests.post(
                    "http://localhost:3001/api/sensor-data",
                    json=sensor_payload,
                    timeout=2
                )
                if response.status_code == 200:  # Changed from 201 to 200
                    print(f"📱 Frontend real-time update sent for sensor {sensor_id}")
                else:
                    print(f"⚠️ Frontend update failed: {response.status_code} - {response.text}")

                # Blockchain TX data is already included in sensor_payload above
                # No need for separate blockchain-commit call since we're sending everything together
                
            except requests.exceptions.ConnectTimeout:
                print(f"⚠️ Node backend unavailable for real-time updates (timeout)")
            except requests.exceptions.ConnectionError:
                print(f"⚠️ Node backend unavailable for real-time updates (connection error)")
            except Exception as push_err:
                print(f"⚠️ Failed to push to Node backend: {push_err}")

            # ---- 6. Update in-memory blockchain state ----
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

            print(f"💾 [{sensor_id}] Stored {status} (roothash={roothash_hex}, tx={tx})")
            print(f"🔒 Data encrypted and stored in MongoDB only")

        except Exception as e:
            print("❌ Error in _store_single:", e)
            traceback.print_exc()

    def debug_storage_counts(self):
        """Debug method to check storage counts"""
        print("\n🔍 DEBUG STORAGE COUNTS:")
        total_bc = sum(len(st.blockchain_data) for st in self.sensors.values())
        total_mongo = self.db.get_write_count()
        
        print(f"   - Blockchain writes (in-memory): {total_bc}")
        print(f"   - MongoDB writes (counter): {total_mongo}")
        
        # Check actual MongoDB count of encrypted documents
        try:
            actual_mongo_count = self.db.col.count_documents({})
            encrypted_count = self.db.col.count_documents({"enc": {"$exists": True}})
            print(f"   - MongoDB total documents: {actual_mongo_count}")
            print(f"   - MongoDB encrypted documents: {encrypted_count}")
            
            # Check per sensor
            for sensor_id in self.sensors:
                sensor_count = self.db.col.count_documents({"sensor_id": sensor_id, "enc": {"$exists": True}})
                print(f"   - Sensor {sensor_id} encrypted records: {sensor_count}")
                
        except Exception as e:
            print(f"   - MongoDB count error: {e}")

    # ---------- Real-time Runner ----------
    def run_realtime(self):
        if not self.models_loaded:
            print("❌ Cannot proceed: models not loaded")
            return False

        print("\n" + "="*70)
        print("🚀 ENHANCED REAL-TIME PIPELINE (IMPROVED RF & LSTM LOGIC)")
        print("="*70)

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

                # Periodically flush normal segments
                for sid, state in list(self.sensors.items()):
                    if state.normal_segment_start is not None and len(state.normal_segment_data) >= self.trend_window_size:
                        self._process_normal_segment(sid)
                        state.normal_segment_start = None
                        state.normal_segment_data = []

                time.sleep(0.05)

        except KeyboardInterrupt:
            print("\n🛑 Stopping real-time processing...")

            # Flush remaining segments
            for sid, st in self.sensors.items():
                if st.normal_segment_data:
                    self._process_normal_segment(sid)
                    print(f"📦 Flushed trailing normal segment for sensor {sid}")
                    st.normal_segment_start = None
                    st.normal_segment_data = []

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
            self.debug_storage_counts()
            return True

    # ---------- Reporting ----------
    def save_results(self):
        try:
            if self.received_data:
                os.makedirs("pipeline", exist_ok=True)
                pd.DataFrame(self.received_data).to_csv("pipeline/intermediate_received.csv", index=False)
                print(f"📝 Saved pipeline/intermediate_received.csv ({len(self.received_data)} rows)")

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
        """Generate comprehensive report with IMPROVED logic metrics"""
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages

        try:
            original_total = len(self.received_data)
            if original_total == 0:
                print("⚠️ No data received, skipping report")
                return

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

            baseline_blockchain = original_total
            baseline_mongo = original_total
            actual_mongo = self.db.get_write_count()

            os.makedirs("pipeline", exist_ok=True)
            report_path = "pipeline/report_enhanced_real_time.pdf"

            with PdfPages(report_path) as pdf:
                # Cover page
                fig = plt.figure(figsize=(11.69, 8.27))
                fig.suptitle("Enhanced Real-time IoT Processing Report\n(Improved RF & LSTM Logic)", fontsize=18, y=0.98)

                lines = [
                    f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
                    "",
                    "🔥 IMPROVEMENTS:",
                    "  ✅ Dynamic LSTM training per normal segment",
                    "  ✅ Peak-based trend point extraction",
                    "  ✅ Optimized feature scaling",
                    "  ✅ Consecutive anomaly filtering",
                    "",
                    f"ORIGINAL DATA:",
                    f"  - Total records received: {original_total:,}",
                    "",
                    f"RANDOM FOREST (IMPROVED):",
                    f"  - Detected anomalies: {rf_anomalies:,} ({(rf_anomalies/len(all_proc)*100 if all_proc else 0):.1f}%)",
                    f"  - Detected normal: {rf_normal:,} ({(rf_normal/len(all_proc)*100 if all_proc else 0):.1f}%)",
                    "",
                    f"BLOCKCHAIN STORAGE:",
                    f"  - Total stored: {blockchain_total:,}",
                    f"  - First anomalies stored: {bc_anom:,}",
                    f"  - Trend points stored: {bc_norm:,}",
                    "",
                    f"MONGODB:",
                    f"  - Total writes: {actual_mongo:,}",
                    "",
                    f"EFFICIENCY:",
                    f"  - Data reduction: {data_reduction:.1f}%",
                    f"  - Saved blockchain txs: {baseline_blockchain - blockchain_total:,}",
                    f"  - Saved MongoDB writes: {baseline_mongo - actual_mongo:,}",
                ]
                fig.text(0.06, 0.92, "\n".join(lines), fontsize=11, va="top", family='monospace')
                pdf.savefig(fig)
                plt.close(fig)

                # Global charts
                fig = plt.figure(figsize=(11.69, 8.27))
                ax = fig.add_subplot(111)
                categories = ["Received", "Stored (BC)"]
                values = [original_total, blockchain_total]
                ax.bar(categories, values, color=['#3498db', '#2ecc71'])
                ax.set_title("Records: Received vs Stored on Blockchain")
                ax.set_ylabel("Count")
                for i, v in enumerate(values):
                    ax.text(i, v, f"{v:,}", ha="center", va="bottom")
                pdf.savefig(fig)
                plt.close(fig)

                # Per-sensor pages
                sensors = sorted(self.sensors.keys())
                for sid in sensors:
                    st = self.sensors[sid]
                    proc = st.processed_data
                    bc = st.blockchain_data

                    total = len(proc)
                    anoms = sum(1 for r in proc if r.get("rf_prediction", 0) == 1)
                    norms = total - anoms
                    commits = len(bc)

                    fig = plt.figure(figsize=(11.69, 8.27))
                    fig.suptitle(f"Sensor {sid} — Summary", fontsize=16)

                    top_text = [
                        f"Records processed: {total:,}",
                        f"Anomalies (RF): {anoms:,} ({(anoms/total*100 if total else 0):.1f}%)",
                        f"Normals (RF): {norms:,}",
                        f"Blockchain commits: {commits:,}",
                    ]
                    fig.text(0.06, 0.92, "\n".join(top_text), fontsize=12, va="top")

                    if proc:
                        xs = [int(r.get("epoch", i)) for i, r in enumerate(proc)]
                        ys_anom = [1 if r.get("rf_prediction", 0) == 1 else 0 for r in proc]
                        ax = fig.add_subplot(111)
                        ax.plot(xs, ys_anom, drawstyle="steps-mid", linewidth=2)
                        ax.set_title("Anomaly Timeline")
                        ax.set_ylabel("Anomaly Flag")
                        ax.set_xlabel("Epoch")
                        
                        commit_x = [int(r.get("epoch", 0)) for r in bc]
                        if commit_x:
                            commit_y = [1.05] * len(commit_x)
                            ax.scatter(commit_x, commit_y, marker="x", s=100, color='red', zorder=5)

                    pdf.savefig(fig)
                    plt.close(fig)

                # Comparison page
                fig = plt.figure(figsize=(11.69, 8.27))
                ax = fig.add_subplot(111)
                labels = ["Blockchain", "MongoDB"]
                actuals = [blockchain_total, actual_mongo]
                baselines = [baseline_blockchain, baseline_mongo]
                x = np.arange(len(labels))
                width = 0.35
                ax.bar(x - width/2, baselines, width, label="What-if (no processing)", color='#e74c3c')
                ax.bar(x + width/2, actuals, width, label="Actual (Enhanced)", color='#2ecc71')
                ax.set_title("What-if vs Actual Writes (Enhanced Logic)")
                ax.set_xticks(x, labels)
                ax.set_ylabel("Count")
                ax.legend()
                for i, (b, a) in enumerate(zip(baselines, actuals)):
                    ax.text(i - width/2, b, f"{b:,}", ha="center", va="bottom")
                    ax.text(i + width/2, a, f"{a:,}", ha="center", va="bottom")
                pdf.savefig(fig)
                plt.close(fig)

            # Text report
            report_txt = f"""
Enhanced Real-time IoT Processing Report
========================================
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

🔥 IMPROVEMENTS APPLIED:
- Dynamic LSTM training per normal segment
- Peak-based trend point extraction
- Optimized window size (5 for better performance)
- Consecutive anomaly filtering

ORIGINAL DATA:
- Total records received: {original_total:,}

RANDOM FOREST (ENHANCED):
- Detected anomalies: {rf_anomalies:,} ({(rf_anomalies/len(all_proc)*100 if all_proc else 0):.1f}%)
- Detected normal: {rf_normal:,} ({(rf_normal/len(all_proc)*100 if all_proc else 0):.1f}%)

BLOCKCHAIN STORAGE:
- Total stored: {blockchain_total:,}
- First anomalies stored: {bc_anom:,}
- Trend points stored: {bc_norm:,}

MONGODB:
- Total writes: {actual_mongo:,}

EFFICIENCY:
- Data reduction: {data_reduction:.1f}%
- Saved blockchain txs: {baseline_blockchain - blockchain_total:,}
- Saved MongoDB writes: {baseline_mongo - actual_mongo:,}
"""
            with open("pipeline/enhanced_processing_report.txt", "w", encoding="utf-8") as f:
                f.write(report_txt)

            print(f"📄 Saved PDF report: {report_path}")
            print(f"📄 Saved text report: pipeline/enhanced_processing_report.txt")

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