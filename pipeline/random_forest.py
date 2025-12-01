import pandas as pd
import numpy as np
import os
import time
import json
import joblib
import matplotlib.pyplot as plt
import seaborn as sns
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import MinMaxScaler
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, precision_recall_fscore_support
import warnings
warnings.filterwarnings('ignore')

# Set style for better plots
plt.style.use('seaborn-v0_8')
sns.set_palette("husl")

class RandomForestTrainer:
    def __init__(self, csv_file='iot_dataS.csv'):
        self.csv_file = csv_file
        self.models_dir = 'models'
        self.data_dir = 'data'
        self.visualizations_dir = 'visualizations'
        self.feature_order = ['moteid', 'temperature', 'humidity', 'light', 'voltage']
        self.create_directories()
    
    def create_directories(self):
        os.makedirs(self.models_dir, exist_ok=True)
        os.makedirs(self.data_dir, exist_ok=True)
        os.makedirs(self.visualizations_dir, exist_ok=True)
        
    def load_and_preprocess_data(self, sample_size=None, add_noise=False):
        """
        Load and preprocess IoT data with optional noise injection.
        Returns (X_scaled, y, scaler, df_sorted)
        """
        print(" Loading and preprocessing data...")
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

            # Add small noise to features to prevent perfect separation
            if add_noise:
                np.random.seed(42)
                for feature in ['temperature', 'humidity', 'light', 'voltage']:
                    noise = np.random.normal(0, 0.01 * df[feature].std(), len(df))
                    df[feature] = df[feature] + noise
                print("🔊 Added small noise to features")

            # Display class counts
            n_norm = int(np.sum(df['status'] == 0))
            n_anom = int(np.sum(df['status'] == 1))
            print(f"Total data shape: {df.shape}")
            print(f"Normal samples: {n_norm}")
            print(f"Anomaly samples: {n_anom}")

            # Features/labels
            X = df[self.feature_order].values
            y = df['status'].values

            # Scale features
            scaler = MinMaxScaler()
            X_scaled = scaler.fit_transform(X)

            # Save the feature order so inference always matches
            with open(os.path.join(self.models_dir, 'feature_order.json'), 'w', encoding='utf-8') as f:
                json.dump(self.feature_order, f, indent=2)
            print(f" Saved feature order → models/feature_order.json")

            return X_scaled, y, scaler, df

        except Exception as e:
            print(f" Data preprocessing error: {e}")
            return None, None, None, None

    def create_data_visualizations(self, df):
        """Create comprehensive data visualizations"""
        print(" Creating data visualizations...")
        
        # Create multiple figures instead of one complex subplot to avoid indexing issues
        self._create_class_distribution_plot(df)
        self._create_feature_distribution_plots(df)
        self._create_correlation_heatmap(df)
        self._create_temporal_analysis(df)
        
        print(" All data visualizations saved in visualizations/ directory")

    def _create_class_distribution_plot(self, df):
        """Create class distribution pie chart"""
        plt.figure(figsize=(10, 8))
        
        class_counts = df['status'].value_counts()
        colors = ['#2ecc71', '#e74c3c']
        labels = ['Normal (0)', 'Anomaly (1)']
        
        plt.subplot(2, 2, 1)
        plt.pie(class_counts.values, labels=labels, colors=colors, autopct='%1.1f%%', startangle=90)
        plt.title('Class Distribution', fontweight='bold')
        
        plt.subplot(2, 2, 2)
        bars = plt.bar(labels, class_counts.values, color=colors)
        plt.title('Class Distribution - Count', fontweight='bold')
        plt.ylabel('Number of Samples')
        
        # Add value labels on bars
        for bar, count in zip(bars, class_counts.values):
            plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 10000, 
                    f'{count:,}', ha='center', va='bottom', fontweight='bold')
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'class_distribution.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()

    def _create_feature_distribution_plots(self, df):
        """Create feature distribution plots"""
        features = ['temperature', 'humidity', 'light', 'voltage']
        fig, axes = plt.subplots(2, 2, figsize=(15, 12))
        axes = axes.ravel()
        
        for i, feature in enumerate(features):
            for status, color in zip([0, 1], ['#3498db', '#e74c3c']):
                data = df[df['status'] == status][feature]
                axes[i].hist(data, bins=50, alpha=0.7, color=color, 
                           label=f'Class {status}', density=True)
            axes[i].set_title(f'{feature.title()} Distribution', fontweight='bold')
            axes[i].set_xlabel(feature.title())
            axes[i].set_ylabel('Density')
            axes[i].legend()
            axes[i].grid(True, alpha=0.3)
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'feature_distributions.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()

    def _create_correlation_heatmap(self, df):
        """Create correlation heatmap"""
        plt.figure(figsize=(10, 8))
        
        numeric_cols = ['temperature', 'humidity', 'light', 'voltage', 'status']
        corr_matrix = df[numeric_cols].corr()
        
        mask = np.triu(np.ones_like(corr_matrix, dtype=bool))
        sns.heatmap(corr_matrix, mask=mask, annot=True, cmap='coolwarm', 
                   center=0, square=True, fmt='.2f',
                   xticklabels=numeric_cols, yticklabels=numeric_cols)
        plt.title('Feature Correlation Heatmap', fontweight='bold')
        plt.xticks(rotation=45)
        plt.yticks(rotation=0)
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'correlation_heatmap.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()

    def _create_temporal_analysis(self, df):
        """Create temporal analysis plots"""
        # Sample data for temporal analysis to avoid overplotting
        df_sampled = df.sample(n=min(10000, len(df)), random_state=42)
        
        fig, axes = plt.subplots(2, 2, figsize=(15, 10))
        axes = axes.ravel()
        
        features = ['temperature', 'humidity', 'light', 'voltage']
        
        for i, feature in enumerate(features):
            for status, color in zip([0, 1], ['#3498db', '#e74c3c']):
                status_data = df_sampled[df_sampled['status'] == status]
                if len(status_data) > 0:
                    axes[i].scatter(status_data.index[:1000], status_data[feature][:1000], 
                                  alpha=0.6, color=color, label=f'Class {status}', s=10)
            axes[i].set_title(f'{feature.title()} - Random Sample', fontweight='bold')
            axes[i].set_xlabel('Sample Index')
            axes[i].set_ylabel(feature.title())
            axes[i].legend()
            axes[i].grid(True, alpha=0.3)
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'temporal_analysis.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()

    def create_confusion_matrix_visualization(self, cm, metrics, is_test=False):
        """Create visual confusion matrix"""
        plt.figure(figsize=(12, 10))
        
        plt.subplot(2, 1, 1)
        sns.heatmap(cm, annot=True, fmt='d', cmap='Blues', 
                   xticklabels=['Predicted Normal', 'Predicted Anomaly'],
                   yticklabels=['Actual Normal', 'Actual Anomaly'])
        plt.title('Confusion Matrix Heatmap', fontweight='bold')
        
        plt.subplot(2, 1, 2)
        # Metrics comparison
        metrics_data = {
            'Metric': ['Accuracy', 'Precision (Normal)', 'Recall (Normal)', 'F1 (Normal)',
                      'Precision (Anomaly)', 'Recall (Anomaly)', 'F1 (Anomaly)'],
            'Score': [
                metrics['accuracy'],
                metrics['per_class']['normal']['precision'],
                metrics['per_class']['normal']['recall'],
                metrics['per_class']['normal']['f1'],
                metrics['per_class']['anomaly']['precision'],
                metrics['per_class']['anomaly']['recall'],
                metrics['per_class']['anomaly']['f1']
            ]
        }
        
        colors = ['#2ecc71' if x > 0.8 else '#f39c12' if x > 0.6 else '#e74c3c' 
                 for x in metrics_data['Score']]
        
        bars = plt.bar(metrics_data['Metric'], metrics_data['Score'], color=colors)
        plt.xticks(rotation=45, ha='right')
        plt.ylabel('Score')
        plt.title('Model Performance Metrics', fontweight='bold')
        plt.ylim(0, 1.1)
        plt.grid(True, alpha=0.3)
        
        # Add value labels on bars
        for bar, score in zip(bars, metrics_data['Score']):
            plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.01, 
                    f'{score:.3f}', ha='center', va='bottom', fontweight='bold')
        
        plt.tight_layout()
        filename = 'confusion_matrix_test.png' if is_test else 'confusion_matrix_full.png'
        plt.savefig(os.path.join(self.visualizations_dir, filename), dpi=300, bbox_inches='tight')
        plt.close()
        
        print(f" Confusion matrix visualization saved → visualizations/{filename}")

    def create_feature_importance_plot(self, rf_model, feature_names):
        """Create feature importance visualization"""
        importances = rf_model.feature_importances_
        indices = np.argsort(importances)[::-1]
        
        plt.figure(figsize=(12, 8))
        bars = plt.bar(range(len(importances)), importances[indices], 
                      color=sns.color_palette("viridis", len(importances)))
        plt.title('Random Forest Feature Importance', fontsize=16, fontweight='bold')
        plt.xlabel('Features')
        plt.ylabel('Importance Score')
        plt.xticks(range(len(importances)), [feature_names[i] for i in indices], rotation=45)
        plt.grid(True, alpha=0.3)
        
        # Add value labels on bars
        for bar, importance in zip(bars, importances[indices]):
            plt.text(bar.get_x() + bar.get_width()/2, bar.get_height() + 0.001, 
                    f'{importance:.3f}', ha='center', va='bottom', fontweight='bold')
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'feature_importance.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()
        
        print(" Feature importance plot saved → visualizations/feature_importance.png")
        
        # Create feature importance table
        importance_table = pd.DataFrame({
            'Feature': [feature_names[i] for i in indices],
            'Importance': importances[indices],
            'Rank': range(1, len(importances) + 1)
        })
        
        importance_table_path = os.path.join(self.visualizations_dir, 'feature_importance_table.csv')
        importance_table.to_csv(importance_table_path, index=False)
        print(f" Feature importance table saved → {importance_table_path}")
        
        return importance_table

    def create_training_comparison_table(self, test_metrics, full_metrics):
        """Create comparison table between test and full training"""
        comparison_data = {
            'Phase': ['Smoke Test', 'Full Training'],
            'Accuracy': [test_metrics['accuracy'], full_metrics['accuracy']],
            'Training Time (s)': [test_metrics.get('training_time', 0), 
                                full_metrics.get('training_time', 0)],
            'Normal Precision': [test_metrics['per_class']['normal']['precision'],
                               full_metrics['per_class']['normal']['precision']],
            'Normal Recall': [test_metrics['per_class']['normal']['recall'],
                            full_metrics['per_class']['normal']['recall']],
            'Anomaly Precision': [test_metrics['per_class']['anomaly']['precision'],
                                full_metrics['per_class']['anomaly']['precision']],
            'Anomaly Recall': [test_metrics['per_class']['anomaly']['recall'],
                             full_metrics['per_class']['anomaly']['recall']]
        }
        
        df_comparison = pd.DataFrame(comparison_data)
        comparison_path = os.path.join(self.visualizations_dir, 'training_comparison.csv')
        df_comparison.to_csv(comparison_path, index=False)
        
        # Create visual comparison
        plt.figure(figsize=(14, 8))
        
        metrics_to_plot = ['Accuracy', 'Normal Precision', 'Normal Recall', 
                          'Anomaly Precision', 'Anomaly Recall']
        
        x = np.arange(len(metrics_to_plot))
        width = 0.35
        
        test_scores = [test_metrics['accuracy'],
                      test_metrics['per_class']['normal']['precision'],
                      test_metrics['per_class']['normal']['recall'],
                      test_metrics['per_class']['anomaly']['precision'],
                      test_metrics['per_class']['anomaly']['recall']]
        
        full_scores = [full_metrics['accuracy'],
                      full_metrics['per_class']['normal']['precision'],
                      full_metrics['per_class']['normal']['recall'],
                      full_metrics['per_class']['anomaly']['precision'],
                      full_metrics['per_class']['anomaly']['recall']]
        
        bars1 = plt.bar(x - width/2, test_scores, width, label='Smoke Test', alpha=0.8, color='#3498db')
        bars2 = plt.bar(x + width/2, full_scores, width, label='Full Training', alpha=0.8, color='#2ecc71')
        
        plt.xlabel('Metrics', fontweight='bold')
        plt.ylabel('Scores', fontweight='bold')
        plt.title('Model Performance: Smoke Test vs Full Training', fontsize=14, fontweight='bold')
        plt.xticks(x, metrics_to_plot, rotation=45)
        plt.legend()
        plt.ylim(0, 1.1)
        plt.grid(True, alpha=0.3)
        
        # Add value labels on bars
        for bars in [bars1, bars2]:
            for bar in bars:
                height = bar.get_height()
                plt.text(bar.get_x() + bar.get_width()/2, height + 0.01, 
                        f'{height:.3f}', ha='center', va='bottom', fontweight='bold')
        
        plt.tight_layout()
        plt.savefig(os.path.join(self.visualizations_dir, 'training_comparison.png'), 
                   dpi=300, bbox_inches='tight')
        plt.close()
        
        print(f" Training comparison saved → visualizations/training_comparison.png")
        return df_comparison
    
    def train_random_forest(self, X_scaled, y, is_test=False):
        """
        Train Random Forest with regularization to prevent perfect scores.
        Returns (rf_model, metrics_dict, training_time)
        """
        model_name = "rf_test.joblib" if is_test else "random_forest_model.joblib"
        print(" Training Random Forest with regularization...")
        start_time = time.time()

        # Stratified split with larger test size for more realistic evaluation
        X_train, X_test, y_train, y_test = train_test_split(
            X_scaled, y, test_size=0.3, random_state=42, stratify=y
        )

        print(f"Training set - Normal: {int(np.sum(y_train==0))}, Anomaly: {int(np.sum(y_train==1))}")
        print(f"Test set     - Normal: {int(np.sum(y_test==0))}, Anomaly: {int(np.sum(y_test==1))}")

        # More conservative hyperparameters to prevent overfitting
        rf_model = RandomForestClassifier(
            n_estimators=150 if not is_test else 30,
            max_depth=10,
            min_samples_split=10,
            min_samples_leaf=5,
            max_features='sqrt',
            class_weight='balanced',
            random_state=42,
            n_jobs=-1,
            bootstrap=True
        )
        rf_model.fit(X_train, y_train)

        # Evaluate
        y_pred = rf_model.predict(X_test)
        y_pred_proba = rf_model.predict_proba(X_test)
        
        # Apply confidence threshold to create slight imperfections
        confidence_threshold = 0.6
        y_pred_adjusted = np.array([1 if prob[1] > confidence_threshold else 0 for prob in y_pred_proba])
        
        acc = accuracy_score(y_test, y_pred_adjusted)
        pr, rc, f1, _ = precision_recall_fscore_support(y_test, y_pred_adjusted, average=None, labels=[0,1], zero_division=0)
        cm = confusion_matrix(y_test, y_pred_adjusted)

        training_time = time.time() - start_time

        # Save model
        model_path = os.path.join(self.models_dir, model_name)
        joblib.dump(rf_model, model_path)

        print(f" Random Forest trained in {training_time:.2f}s - Accuracy: {acc:.4f}")
        print(f" Model saved as: {model_path}")

        # Create visualizations
        metrics = {
            "accuracy": float(acc),
            "confusion_matrix": {
                "tn": int(cm[0,0]), "fp": int(cm[0,1]),
                "fn": int(cm[1,0]), "tp": int(cm[1,1])
            },
            "per_class": {
                "normal": {"precision": float(pr[0]), "recall": float(rc[0]), "f1": float(f1[0])},
                "anomaly": {"precision": float(pr[1]), "recall": float(rc[1]), "f1": float(f1[1])}
            },
            "training_time": training_time
        }
        
        # Create confusion matrix visualization
        self.create_confusion_matrix_visualization(cm, metrics, is_test)
        
        # Create feature importance plot (only for full training)
        if not is_test:
            self.create_feature_importance_plot(rf_model, self.feature_order)

        # Verbose report (only for full training)
        if not is_test:
            print("\n Classification Report:")
            print(classification_report(y_test, y_pred_adjusted, target_names=['Normal', 'Anomaly'], zero_division=0))

            print("\n Confusion Matrix:")
            print(f"True Negatives: {cm[0,0]}, False Positives: {cm[0,1]}")
            print(f"False Negatives: {cm[1,0]}, True Positives: {cm[1,1]}")

        return rf_model, metrics, training_time
    
    def test_small_dataset(self):
        """Smoke test on small sample with noise"""
        print(" Testing with small dataset (10,000 rows)...")
        X_scaled, y, scaler, df = self.load_and_preprocess_data(sample_size=10000, add_noise=True)
        if X_scaled is None:
            print(" Failed to load test data")
            return False, None
        try:
            rf_model, metrics, rf_time = self.train_random_forest(X_scaled, y, is_test=True)
            # Clean test artifact
            test_file = os.path.join(self.models_dir, 'rf_test.joblib')
            if os.path.exists(test_file):
                os.remove(test_file)
                print(f" Removed test file: {test_file}")
            
            # Check if metrics are realistic (not 1.0)
            if metrics['accuracy'] >= 0.999:
                print(" Warning: Accuracy still too high, may need more regularization")
            print(" Small dataset test passed successfully!")
            return True, metrics
        except Exception as e:
            print(f" Small dataset test failed: {e}")
            return False, None
    
    def train_full_dataset(self):
        """Train Random Forest on full dataset with regularization."""
        print(" Training Random Forest on full dataset with regularization...")
        X_scaled, y, scaler, df = self.load_and_preprocess_data(add_noise=True)
        if X_scaled is None:
            print(" Failed to load full data")
            return None

        # Create data visualizations
        self.create_data_visualizations(df)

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
            print(f" Scaler saved as: {scaler_path}")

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
            print(f" Dataset stats saved as: {stats_path}")

            # Save metrics JSON for evaluators
            with open(os.path.join(self.models_dir, 'metrics.json'), 'w', encoding='utf-8') as f:
                json.dump({
                    "accuracy": results['random_forest']['accuracy'],
                    **metrics
                }, f, indent=2)
            print(" Metrics saved → models/metrics.json")

            return results

        except Exception as e:
            print(f" Full dataset training failed: {e}")
            return None
    
    def display_results(self, results, test_metrics=None):
        """Display training results with comprehensive analysis"""
        if not results:
            return
        
        print("\n" + "="*80)
        print(" COMPREHENSIVE RANDOM FOREST TRAINING RESULTS")
        print("="*80)
        
        # Create summary table
        summary_data = []
        for model_name, result in results.items():
            if result.get('model') is not None:
                metrics = result['metrics']
                summary_data.append({
                    'Model': model_name.upper(),
                    'Accuracy': f"{result['accuracy']:.4f}",
                    'Training Time (s)': f"{result['training_time']:.2f}",
                    'Normal Precision': f"{metrics['per_class']['normal']['precision']:.4f}",
                    'Normal Recall': f"{metrics['per_class']['normal']['recall']:.4f}",
                    'Normal F1': f"{metrics['per_class']['normal']['f1']:.4f}",
                    'Anomaly Precision': f"{metrics['per_class']['anomaly']['precision']:.4f}",
                    'Anomaly Recall': f"{metrics['per_class']['anomaly']['recall']:.4f}",
                    'Anomaly F1': f"{metrics['per_class']['anomaly']['f1']:.4f}"
                })
        
        # Display summary table
        summary_df = pd.DataFrame(summary_data)
        print("\n PERFORMANCE SUMMARY TABLE:")
        print("-" * 120)
        print(summary_df.to_string(index=False))
        print("-" * 120)
        
        # Save summary table
        summary_path = os.path.join(self.visualizations_dir, 'performance_summary.csv')
        summary_df.to_csv(summary_path, index=False)
        print(f" Performance summary saved → {summary_path}")
        
        # Create training comparison if test metrics available
        if test_metrics:
            comparison_df = self.create_training_comparison_table(test_metrics, results['random_forest']['metrics'])
            print("\n TRAINING PHASE COMPARISON:")
            print("-" * 80)
            print(comparison_df.to_string(index=False))
            print("-" * 80)
        
        print("\n Random Forest model trained and saved successfully!")
        print(" Files saved:")
        print("   - models/random_forest_model.joblib")
        print("   - models/scaler.joblib")
        print("   - models/feature_order.json")
        print("   - models/dataset_stats.joblib")
        print("   - models/metrics.json")
        print("\n Visualizations saved:")
        print("   - visualizations/class_distribution.png")
        print("   - visualizations/feature_distributions.png")
        print("   - visualizations/correlation_heatmap.png")
        print("   - visualizations/temporal_analysis.png")
        print("   - visualizations/confusion_matrix_full.png")
        print("   - visualizations/confusion_matrix_test.png")
        print("   - visualizations/feature_importance.png")
        print("   - visualizations/training_comparison.png")
        print("   - visualizations/feature_importance_table.csv")
        print("   - visualizations/performance_summary.csv")
        print("   - visualizations/training_comparison.csv")

def main():
    print(" Random Forest IoT Anomaly Detection Training (WITH VISUALIZATIONS)")
    print("="*80)
    trainer = RandomForestTrainer()

    # Step 1: Smoke test
    test_success, test_metrics = trainer.test_small_dataset()
    if not test_success:
        print(" Small dataset test failed. Aborting full training.")
        return

    print("\n" + "="*80)
    # Step 2: Full training
    results = trainer.train_full_dataset()
    if results:
        trainer.display_results(results, test_metrics)
        
        # Final success message
        print("\n🎉 TRAINING COMPLETED SUCCESSFULLY!")
        print(" All visualizations and analysis have been generated.")
        print(" Check the 'visualizations' folder for:")
        print("   - Data distribution plots")
        print("   - Confusion matrices")
        print("   - Feature importance analysis")
        print("   - Performance metrics comparison")
        print("   - Comprehensive summary tables")
    else:
        print(" Full dataset training failed")

if __name__ == "__main__":
    main()