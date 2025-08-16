# ================================
# process_and_filter.py  (MERGED)
# Single-file pipeline:
# - Loads config.yaml
# - Loads RF model + scaler
# - Runs anomaly & trend pipeline
# - Commits summaries to blockchain
# - Stores full data to MongoDB
# - Signs records if RSA PEM keys exist
# - Emits rich, real-time console logs
# ================================

import os
import json
import yaml
import time
import math
import hashlib
import warnings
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

# Optional RSA signing (if you have PEM keys in config)
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.backends import default_backend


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
# Blockchain writer (direct, without helper files)
# Contract: BatchCommit.commitBatch(bytes32 rootHash, uint256 startTs, uint256 endTs, uint32 count, string modelVersion)
# -------------------------------
class BlockchainWriter:
    def __init__(self, cfg_blockchain: dict):
        self.rpc_url = cfg_blockchain["rpc_url"]
        self.contract_address = Web3.to_checksum_address(cfg_blockchain["contract_address"])
        self.account_address = Web3.to_checksum_address(cfg_blockchain["account_address"])
        self.private_key = cfg_blockchain["private_key"]

        # ABI file path (use your Hardhat artifact path)
        abi_path = cfg_blockchain.get("abi_file", "blockchain/artifacts/contracts/BatchCommit.sol/BatchCommit.json")
        if not os.path.exists(abi_path):
            # fallback to minimal ABI so we can still run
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

    def commit_batch(self, records: list[dict], model_version: str = "v1.0") -> str:
        if not records:
            raise ValueError("No records to commit")

        start_ts = int(records[0]["epoch"])
        end_ts = int(records[-1]["epoch"])
        count = len(records)
        root_hash = self._sha256_canonical(records)

        # Build + sign + send
        nonce = self.w3.eth.get_transaction_count(self.account_address)
        txn = self.contract.functions.commitBatch(
            root_hash, start_ts, end_ts, count, model_version
        ).build_transaction({
            "from": self.account_address,
            "nonce": nonce,
            "gas": 300000,
            "gasPrice": self.w3.to_wei("1", "gwei"),
        })
        signed = self.w3.eth.account.sign_transaction(txn, private_key=self.private_key)
        tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
        receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash)
        print(f"✅ Blockchain commit confirmed. tx={tx_hash.hex()} | blocks={receipt.blockNumber}")
        return tx_hash.hex()


# -------------------------------
# Off-chain store (MongoDB)
# -------------------------------
class OffchainStore:
    def __init__(self, cfg_db: dict):
        self.client = MongoClient(cfg_db["uri"])
        self.db = self.client[cfg_db["database"]]
        self.col = self.db[cfg_db["collection"]]
        print(f"🗄️  MongoDB connected: {cfg_db['uri']} db={cfg_db['database']} col={cfg_db['collection']}")

    def store(self, data: dict | list[dict]):
        if isinstance(data, list):
            if data:
                self.col.insert_many(data)
                print(f"💾 MongoDB: inserted {len(data)} docs")
        else:
            self.col.insert_one(data)
            print("💾 MongoDB: inserted 1 doc")


# -------------------------------
# Enhanced IoT Data Processor (your original logic, integrated)
# -------------------------------
class EnhancedIoTDataProcessor:
    def __init__(self, config: dict):
        # Config / Clients
        self.config = config
        self.bc = BlockchainWriter(config["blockchain"])
        self.db = OffchainStore(config["offchain_db"])
        self.signer = Signer(config["security"].get("private_key_path")) if "security" in config else Signer(None)

        # ML inits
        self.models_loaded = False
        self.rf_model = None
        self.scaler = None
        self.trend_scaler = MinMaxScaler(feature_range=(0, 1))
        self.trend_window_size = 20

        # Paths
        self.model_path = "models/random_forest_model.joblib"
        self.scaler_path = "models/scaler.joblib"

        self.load_models()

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

    # ---------- Data Prep ----------
    def preprocess_data(self, csv_file="pipeline/intermediate.csv"):
        print(f"🔄 Loading {csv_file} ...")
        try:
            df = pd.read_csv(csv_file)
            print(f"📊 Loaded {len(df)} records")

            df["datetime"] = pd.to_datetime(df["date"] + " " + df["time"], errors="coerce")
            df = df.dropna(subset=["datetime"]).sort_values("datetime").reset_index(drop=True)

            features = ["moteid", "temperature", "humidity", "light", "voltage"]
            X = df[features].values
            X_scaled = self.scaler.transform(X)

            trend_features = ["temperature", "humidity", "light", "voltage"]
            trend_data = df[trend_features].values

            return df, X, X_scaled, trend_data
        except Exception as e:
            print(f"❌ Error preprocessing data: {e}")
            return None, None, None, None

    # ---------- Trend sequences ----------
    def create_trend_sequences(self, data, start_idx, end_idx):
        if end_idx - start_idx < self.trend_window_size:
            return None, None
        segment = data[start_idx:end_idx]
        scaled = self.trend_scaler.fit_transform(segment)
        X, y = [], []
        for i in range(len(scaled) - self.trend_window_size):
            X.append(scaled[i:i + self.trend_window_size])
            y.append(scaled[i + self.trend_window_size])
        return np.array(X), np.array(y)

    def extract_trend_points(self, data, start_idx, end_idx):
        try:
            X, y = self.create_trend_sequences(data, start_idx, end_idx)
            if X is None or len(X) < 10:
                return []
            trend_model = self.build_trend_lstm()
            trend_model.fit(X, y, epochs=5, batch_size=min(32, len(X)), verbose=0)
            pred = trend_model.predict(X, verbose=0)
            pred = self.trend_scaler.inverse_transform(pred)
            actual = self.trend_scaler.inverse_transform(y)
            errors = np.mean(np.abs(pred - actual), axis=1)

            try:
                from scipy.signal import find_peaks
                peaks, _ = find_peaks(errors, distance=10, prominence=np.std(errors))
            except Exception:
                # simple fallback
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
            print(f"⚠️ Trend extraction failed [{start_idx}-{end_idx}]: {e}")
            return [start_idx, end_idx - 1] if end_idx > start_idx else []

    # ---------- Core pipeline ----------
    def process_with_enhanced_pipeline(self, df, X, X_scaled, trend_data):
        print("🌲 Running Random Forest predictions...")
        rf_predictions = self.rf_model.predict(X)
        df["rf_prediction"] = rf_predictions
        df["rf_status"] = df["rf_prediction"].map({0: "normal", 1: "anomaly"})

        # Setup tracking columns
        df["stored_in_blockchain"] = False
        df["skip_reason"] = ""
        df["storage_type"] = ""

        blockchain_data = []
        in_anomaly_sequence = False
        normal_segment_start = None

        print("⚡ Processing stream...")
        i = 0
        while i < len(df):
            rf_pred = int(rf_predictions[i])
            if rf_pred == 1:
                # anomaly
                if normal_segment_start is not None and i > normal_segment_start:
                    # Close normal segment
                    trend_indices = self.extract_trend_points(trend_data, normal_segment_start, i)
                    self._store_trend_points(df, trend_indices, blockchain_data, "trend_normal")
                    normal_segment_start = None

                if not in_anomaly_sequence:
                    self._store_single(df, i, blockchain_data, "anomaly", "RF_first_anomaly")
                    print(f"🚨 First anomaly @ {df.iloc[i]['datetime']} → committed")
                    in_anomaly_sequence = True
                else:
                    df.loc[i, "skip_reason"] = "consecutive_anomaly"
                    print(f"⏭️  Consecutive anomaly @ {df.iloc[i]['datetime']} → skipped")
            else:
                # normal
                if in_anomaly_sequence:
                    in_anomaly_sequence = False
                    normal_segment_start = i
                    print(f"✅ Normal resumed @ {df.iloc[i]['datetime']} → start trend window")
                elif normal_segment_start is None:
                    normal_segment_start = i
            i += 1

        # flush last normal segment
        if normal_segment_start is not None and normal_segment_start < len(df):
            trend_indices = self.extract_trend_points(trend_data, normal_segment_start, len(df))
            self._store_trend_points(df, trend_indices, blockchain_data, "trend_normal")

        print("📈 Enhanced pipeline finished")
        return df, blockchain_data

    # ---------- Storage helpers (integrated BC + Mongo + signing) ----------
    def _sign_record(self, record: dict) -> str | None:
        payload = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
        return self.signer.sign(payload)

    def _commit_and_store(self, records: list[dict], model_version: str):
        # attach signature to each record (offchain)
        signed_records = []
        for r in records:
            sig = self._sign_record(r)
            rec = dict(r)
            if sig:
                rec["signature"] = sig  # off-chain
            signed_records.append(rec)

        # 1) blockchain summary
        tx = self.bc.commit_batch(records, model_version=model_version)
        print(f"⛓️  Blockchain TX: {tx}")

        # 2) full offchain data
        self.db.store(signed_records)

        return tx

    def _store_single(self, df, idx, bc_buffer, status, source):
        row = df.iloc[idx]
        record = {
            "date": row["date"], "time": row["time"], "epoch": int(row["epoch"]),
            "moteid": int(row["moteid"]),
            "temperature": float(row["temperature"]),
            "humidity": float(row["humidity"]),
            "light": float(row["light"]),
            "voltage": float(row["voltage"]),
            "status": status, "source": source
        }
        tx = self._commit_and_store([record], model_version="RF-v1")
        bc_buffer.append(record)
        df.loc[idx, "stored_in_blockchain"] = True
        df.loc[idx, "storage_type"] = source

    def _store_trend_points(self, df, indices, bc_buffer, storage_type):
        if not indices:
            return
        batch = []
        for idx in indices:
            if idx < len(df):
                row = df.iloc[idx]
                rec = {
                    "date": row["date"], "time": row["time"], "epoch": int(row["epoch"]),
                    "moteid": int(row["moteid"]),
                    "temperature": float(row["temperature"]),
                    "humidity": float(row["humidity"]),
                    "light": float(row["light"]),
                    "voltage": float(row["voltage"]),
                    "status": "normal", "source": storage_type
                }
                bc_buffer.append(rec)
                df.loc[idx, "stored_in_blockchain"] = True
                df.loc[idx, "storage_type"] = storage_type
                batch.append(rec)
        if batch:
            tx = self._commit_and_store(batch, model_version="LSTM-v1")
            print(f"📤 Trend batch ({len(batch)}) committed: {tx}")

    # ---------- Reporting ----------
    def save_results(self, processed_df, blockchain_data):
        try:
            out_csv = "pipeline/intermediate_processed.csv"
            processed_df.to_csv(out_csv, index=False)
            print(f"📝 Saved {out_csv} ({len(processed_df)} rows)")

            bc_csv = "pipeline/blockchain.csv"
            pd.DataFrame(blockchain_data).to_csv(bc_csv, index=False)
            print(f"⛓️  Saved {bc_csv} ({len(blockchain_data)} rows)")
        except Exception as e:
            print(f"❌ Save error: {e}")

    def generate_enhanced_report(self, processed_df, blockchain_data):
        try:
            original_total = len(processed_df)
            rf_anomalies = int(processed_df["rf_prediction"].sum())
            rf_normal = original_total - rf_anomalies

            blockchain_total = len(blockchain_data)
            blockchain_anomalies = sum(1 for r in blockchain_data if r["status"] == "anomaly")
            blockchain_normal = blockchain_total - blockchain_anomalies

            trend_stored = processed_df["storage_type"].str.contains("trend", na=False).sum()
            anomaly_stored = processed_df["storage_type"].str.contains("anomaly", na=False).sum()
            consecutive_skipped = (processed_df["skip_reason"] == "consecutive_anomaly").sum()
            data_reduction = ((original_total - blockchain_total) / original_total * 100) if original_total > 0 else 0

            report = f"""
Enhanced IoT Processing & Trend Report
======================================
Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

ORIGINAL DATA:
- Total records: {original_total:,}

RANDOM FOREST:
- Detected anomalies: {rf_anomalies:,} ({(rf_anomalies/original_total*100 if original_total else 0):.1f}%)
- Detected normal: {rf_normal:,} ({(rf_normal/original_total*100 if original_total else 0):.1f}%)

BLOCKCHAIN STORAGE:
- Total stored: {blockchain_total:,}
- Anomaly stored: {blockchain_anomalies:,}
- Trend points stored: {blockchain_normal:,}

BREAKDOWN:
- First anomalies stored: {anomaly_stored:,}
- Trend points stored: {trend_stored:,}
- Consecutive anomalies skipped: {consecutive_skipped:,}

EFFICIENCY:
- Data reduction: {data_reduction:.1f}%
- Storage efficiency: {(blockchain_total/original_total*100 if original_total else 0):.1f}%
"""
            out_txt = "pipeline/enhanced_processing_report.txt"
            with open(out_txt, "w", encoding="utf-8") as f:
                f.write(report)
            print(f"📄 Saved report: {out_txt}")
        except Exception as e:
            print(f"⚠️ Report generation failed: {e}")

    # ---------- Runner ----------
    def run(self, input_csv="pipeline/intermediate.csv"):
        if not self.models_loaded:
            print("❌ Cannot proceed: models not loaded")
            return False
        if not os.path.exists(input_csv):
            print(f"❌ Input CSV not found: {input_csv}")
            return False

        print("\n" + "="*70)
        print("🚀 ENHANCED IoT DATA PROCESSING & BLOCKCHAIN PIPELINE")
        print("="*70)

        df, X, X_scaled, trend_data = self.preprocess_data(input_csv)
        if df is None:
            return False

        processed_df, bc_data = self.process_with_enhanced_pipeline(df, X, X_scaled, trend_data)
        self.save_results(processed_df, bc_data)
        self.generate_enhanced_report(processed_df, bc_data)

        print("\n✅ Pipeline completed.")
        print(f"   - Records processed: {len(processed_df)}")
        print(f"   - Blockchain writes: {len(bc_data)}")
        return True


# -------------------------------
# main
# -------------------------------
if __name__ == "__main__":
    cfg = load_config("config.yaml")
    processor = EnhancedIoTDataProcessor(cfg)
    ok = processor.run("intermediate.csv")
    if not ok:
        raise SystemExit(1)
