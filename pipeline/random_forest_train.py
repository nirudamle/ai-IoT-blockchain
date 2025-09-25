import pandas as pd
import numpy as np
import os
import time
import json
import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, precision_recall_fscore_support

class RandomForestTrainer:
    def __init__(self, csv_file='iot_dataS.csv'):
        self.csv_file = csv_file
        self.models_dir = 'models'
        self.data_dir = 'data'
        self.feature_order = ['moteid', 'temperature', 'humidity', 'light', 'voltage']
        self.create_directories()
    
    def create_directories(self):
        os.makedirs(self.models_dir, exist_ok=True)
        os.makedirs(self.data_dir, exist_ok=True)
        
    def load_and_preprocess_data(self, sample_size=None):
        """
        Load and preprocess IoT data WITHOUT removing anomaly data.
        Returns (X_scaled, y, scaler, df_sorted)
        """
        print("📊 Loading and preprocessing data...")
        try:
            df = pd.read_csv(self.csv_file)
            print(f"Original dataset shape: {df.shape}")

            # Sample if requested
            if sample_size:
                df = df.sample(n=min(sample_size, len(df)), random_state=42)
                print(f"Sampled dataset shape: {df.shape}")

            # Defensive checks for expected cols
            for col in ['date', 'time']:
                if col not in df.columns:
                    raise ValueError(f"Missing required column: '{col}' in {self.csv_file}")

            # Build datetime and sort
            df['datetime'] = pd.to_datetime(df['date'] + ' ' + df['time'], errors='coerce')
            df = df.dropna(subset=['datetime']).sort_values('datetime')

            # Status mapping
            if 'status' not in df.columns:
                raise ValueError("Missing required column: 'status' (expected 'normal'/'anomaly')")
            df['status'] = df['status'].map({'normal': 0, 'anomaly': 1})
            df = df.dropna(subset=['status'])
            df['status'] = df['status'].astype(int)

            # Ensure numeric features exist
            for f in self.feature_order:
                if f not in df.columns:
                    raise ValueError(f"Missing required feature column: '{f}'")
                df[f] = pd.to_numeric(df[f], errors='coerce').fillna(0)

            # Display class counts
            n_norm = int(np.sum(df['status'] == 0))
            n_anom = int(np.sum(df['status'] == 1))
            print(f"Total data shape: {df.shape}")
            print(f"Normal samples: {n_norm}")
            print(f"Anomaly samples: {n_anom}")

            # Features/labels
            X = df[self.feature_order].values
            y = df['status'].values

            # Scale features (IMPORTANT: we will train on X_scaled)
            scaler = MinMaxScaler()
            X_scaled = scaler.fit_transform(X)

            # Save the feature order so inference always matches
            with open(os.path.join(self.models_dir, 'feature_order.json'), 'w', encoding='utf-8') as f:
                json.dump(self.feature_order, f, indent=2)
            print(f"🧭 Saved feature order → models/feature_order.json")

            return X_scaled, y, scaler, df

        except Exception as e:
            print(f"❌ Data preprocessing error: {e}")
            return None, None, None, None
    
    def train_random_forest(self, X_scaled, y, is_test=False):
        """
        Train Random Forest on SCALED features (matches inference).
        Returns (rf_model, metrics_dict, training_time)
        """
        model_name = "rf_test.joblib" if is_test else "random_forest_model.joblib"
        print("🌲 Training Random Forest on SCALED features (with anomaly data)...")
        start_time = time.time()

        # Stratified split
        X_train, X_test, y_train, y_test = train_test_split(
            X_scaled, y, test_size=0.2, random_state=42, stratify=y
        )

        print(f"Training set - Normal: {int(np.sum(y_train==0))}, Anomaly: {int(np.sum(y_train==1))}")
        print(f"Test set     - Normal: {int(np.sum(y_test==0))}, Anomaly: {int(np.sum(y_test==1))}")

        rf_model = RandomForestClassifier(
            n_estimators=200 if not is_test else 50,
            max_depth=15,
            min_samples_split=5,
            min_samples_leaf=2,
            class_weight='balanced',
            random_state=42,
            n_jobs=-1
        )
        rf_model.fit(X_train, y_train)

        # Evaluate
        y_pred = rf_model.predict(X_test)
        acc = accuracy_score(y_test, y_pred)
        pr, rc, f1, _ = precision_recall_fscore_support(y_test, y_pred, average=None, labels=[0,1], zero_division=0)
        cm = confusion_matrix(y_test, y_pred)

        training_time = time.time() - start_time

        # Save model
        model_path = os.path.join(self.models_dir, model_name)
        joblib.dump(rf_model, model_path)

        print(f"✅ Random Forest trained in {training_time:.2f}s - Accuracy: {acc:.4f}")
        print(f"📦 Model saved as: {model_path}")

        # Verbose report (only for full training)
        if not is_test:
            print("\n📊 Classification Report:")
            print(classification_report(y_test, y_pred, target_names=['Normal', 'Anomaly'], zero_division=0))

            print("\n📊 Confusion Matrix:")
            print(f"True Negatives: {cm[0,0]}, False Positives: {cm[0,1]}")
            print(f"False Negatives: {cm[1,0]}, True Positives: {cm[1,1]}")

        metrics = {
            "accuracy": float(acc),
            "confusion_matrix": {
                "tn": int(cm[0,0]), "fp": int(cm[0,1]),
                "fn": int(cm[1,0]), "tp": int(cm[1,1])
            },
            "per_class": {
                "normal": {"precision": float(pr[0]), "recall": float(rc[0]), "f1": float(f1[0])},
                "anomaly": {"precision": float(pr[1]), "recall": float(rc[1]), "f1": float(f1[1])}
            }
        }
        return rf_model, metrics, training_time
    
    def test_small_dataset(self):
        """Smoke test on small sample (uses SCALED features)"""
        print("🧪 Testing with small dataset (10,000 rows)...")
        X_scaled, y, scaler, df = self.load_and_preprocess_data(sample_size=10000)
        if X_scaled is None:
            print("❌ Failed to load test data")
            return False
        try:
            rf_model, metrics, rf_time = self.train_random_forest(X_scaled, y, is_test=True)
            # Clean test artifact
            test_file = os.path.join(self.models_dir, 'rf_test.joblib')
            if os.path.exists(test_file):
                os.remove(test_file)
                print(f"🗑️ Removed test file: {test_file}")
            print("✅ Small dataset test passed successfully!")
            return True
        except Exception as e:
            print(f"❌ Small dataset test failed: {e}")
            return False
    
    def train_full_dataset(self):
        """Train Random Forest on full dataset (SCALED) and persist assets."""
        print("🚀 Training Random Forest on full dataset...")
        X_scaled, y, scaler, df = self.load_and_preprocess_data()
        if X_scaled is None:
            print("❌ Failed to load full data")
            return None

        results = {}
        try:
            rf_model, metrics, rf_time = self.train_random_forest(X_scaled, y)
            results['random_forest'] = {
                'model': rf_model,
                'accuracy': metrics['accuracy'],
                'training_time': rf_time,
                'metrics': metrics
            }

            # Save scaler (used by process_and_filter.py)
            scaler_path = os.path.join(self.models_dir, 'scaler.joblib')
            joblib.dump(scaler, scaler_path)
            print(f"📦 Scaler saved as: {scaler_path}")

            # Save dataset stats (with both classes)
            stats = {
                'temperature': {
                    'mean': float(df['temperature'].mean()),
                    'std': float(df['temperature'].std()),
                    'min': float(df['temperature'].min()),
                    'max': float(df['temperature'].max())
                },
                'humidity': {
                    'mean': float(df['humidity'].mean()),
                    'std': float(df['humidity'].std()),
                    'min': float(df['humidity'].min()),
                    'max': float(df['humidity'].max())
                },
                'light': {
                    'mean': float(df['light'].mean()),
                    'std': float(df['light'].std()),
                    'min': float(df['light'].min()),
                    'max': float(df['light'].max())
                },
                'voltage': {
                    'mean': float(df['voltage'].mean()),
                    'std': float(df['voltage'].std()),
                    'min': float(df['voltage'].min()),
                    'max': float(df['voltage'].max())
                },
                'class_distribution': {
                    'normal': int(np.sum(df['status'] == 0)),
                    'anomaly': int(np.sum(df['status'] == 1))
                }
            }
            stats_path = os.path.join(self.models_dir, 'dataset_stats.joblib')
            joblib.dump(stats, stats_path)
            print(f"📊 Dataset stats saved as: {stats_path}")

            # Save metrics JSON for evaluators
            with open(os.path.join(self.models_dir, 'metrics.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    "accuracy": results['random_forest']['accuracy'],
                    **metrics
                }, f, indent=2)
            print("🧾 Metrics saved → models/metrics.json")

            return results

        except Exception as e:
            print(f"❌ Full dataset training failed: {e}")
            return None
    
    def display_results(self, results):
        """Display training results"""
        if not results:
            return
        print("\n" + "="*60)
        print("📊 RANDOM FOREST TRAINING RESULTS (WITH ANOMALY DATA, SCALED)")
        print("="*60)
        for model_name, result in results.items():
            if result.get('model') is not None:
                print(f"\n🔹 {model_name.upper()}:")
                print(f"   Accuracy: {result['accuracy']:.4f}")
                print(f"   Training Time: {result['training_time']:.2f}s")
        print("\n✅ Random Forest model trained and saved successfully!")
        print("📁 Files saved:")
        print("   - models/random_forest_model.joblib")
        print("   - models/scaler.joblib")
        print("   - models/feature_order.json")
        print("   - models/dataset_stats.joblib")
        print("   - models/metrics.json")

def main():
    print("🚀 Random Forest IoT Anomaly Detection Training (WITH ANOMALY DATA, SCALED)")
    print("="*70)
    trainer = RandomForestTrainer()

    # Step 1: Smoke test
    if not trainer.test_small_dataset():
        print("❌ Small dataset test failed. Aborting full training.")
        return

    print("\n" + "="*70)
    # Step 2: Full training
    results = trainer.train_full_dataset()
    if results:
        trainer.display_results(results)
    else:
        print("❌ Full dataset training failed")

if __name__ == "__main__":
    main()
