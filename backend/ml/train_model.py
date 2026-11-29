"""DRISHTI 2.0 Multi-Model Machine Learning Training & Evaluation Engine
Compares:
1. Random Forest Classifier (Baseline)
2. Gradient Boosting Classifier (Ensemble)
3. Histogram Gradient Boosting (LightGBM-style fast tree ensemble)
Evaluates: Accuracy, Precision, Recall, F1-Score, Confusion Matrix, and Feature Importances.
Saves best model and versioned metadata to disk.
"""
import os
import json
from datetime import datetime
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split, StratifiedKFold, cross_val_score
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier, HistGradientBoostingClassifier
from sklearn.metrics import classification_report, confusion_matrix, accuracy_score, f1_score, precision_score, recall_score

from .dataset_loader import CALIBRATION_CSV, HISTORICAL_CSV, ensure_datasets_exist

ML_DIR = os.path.dirname(__file__)
MODEL_PATH = os.path.join(ML_DIR, "landslide_model.pkl")
META_PATH = os.path.join(ML_DIR, "model_meta.json")

FEATURES = [
    "rainfall",
    "soil_moisture",
    "slope",
    "elevation",
    "vegetation_loss",
    "terrain_instability",
    "soil_composition"
]

TARGET = "risk_level"
CLASSES = ["LOW", "MODERATE", "HIGH", "CRITICAL"]


def train_and_compare_models():
    ensure_datasets_exist()
    df = pd.read_csv(CALIBRATION_CSV)

    X = df[FEATURES]
    y = df[TARGET]

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.20, random_state=42, stratify=y
    )

    models = {
        "Random Forest": RandomForestClassifier(
            n_estimators=250,
            max_depth=12,
            min_samples_split=4,
            min_samples_leaf=2,
            random_state=42,
            n_jobs=-1
        ),
        "Gradient Boosting": GradientBoostingClassifier(
            n_estimators=180,
            max_depth=6,
            learning_rate=0.08,
            random_state=42
        ),
        "HistGradientBoosting": HistGradientBoostingClassifier(
            max_iter=150,
            max_depth=8,
            learning_rate=0.08,
            random_state=42
        )
    }

    results = {}
    best_name = None
    best_f1 = -1.0
    best_model = None

    print("\n" + "=" * 60)
    print(" DRISHTI 2.0 MULTI-MODEL COMPARATIVE EVALUATION")
    print("=" * 60)

    for name, model in models.items():
        # Stratified 5-Fold Cross Validation
        cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
        cv_scores = cross_val_score(model, X_train, y_train, cv=cv, scoring="f1_weighted")

        # Fit on training split
        model.fit(X_train, y_train)
        y_pred = model.predict(X_test)

        acc = accuracy_score(y_test, y_pred)
        f1 = f1_score(y_test, y_pred, average="weighted")
        prec = precision_score(y_test, y_pred, average="weighted", zero_division=0)
        rec = recall_score(y_test, y_pred, average="weighted", zero_division=0)
        cm = confusion_matrix(y_test, y_pred, labels=CLASSES)

        results[name] = {
            "cv_f1_mean": float(np.mean(cv_scores)),
            "cv_f1_std": float(np.std(cv_scores)),
            "test_accuracy": float(acc),
            "test_f1": float(f1),
            "test_precision": float(prec),
            "test_recall": float(rec),
            "confusion_matrix": cm.tolist(),
            "classification_report": classification_report(y_test, y_pred, labels=CLASSES, output_dict=True)
        }

        print(f"\nModel: {name}")
        print(f"  • Cross-Val Weighted F1: {results[name]['cv_f1_mean']:.2%} (+/- {results[name]['cv_f1_std']:.2%})")
        print(f"  • Test Accuracy:         {acc:.2%}")
        print(f"  • Test Weighted F1:      {f1:.2%}")
        print(f"  • Test Precision:        {prec:.2%}")
        print(f"  • Test Recall:           {rec:.2%}")

        if f1 > best_f1:
            best_f1 = f1
            best_name = name
            best_model = model

    # Feature Importance analysis (using Random Forest or Gradient Boosting)
    rf_model = models["Random Forest"]
    importances = rf_model.feature_importances_
    feat_imp = [
        {"feature": feat, "importance": round(float(imp), 4)}
        for feat, imp in sorted(zip(FEATURES, importances), key=lambda x: x[1], reverse=True)
    ]

    print("\nFeature Importances (Random Forest):")
    for item in feat_imp:
        print(f"  - {item['feature']}: {item['importance']:.2%}")

    # Evaluate best model on genuine Historical Landslides benchmark
    hist_df = pd.read_csv(HISTORICAL_CSV)
    hist_X = hist_df[FEATURES]
    hist_y = hist_df[TARGET]
    hist_pred = best_model.predict(hist_X)
    hist_acc = accuracy_score(hist_y, hist_pred)
    print(f"\nBenchmark on {len(hist_df)} Genuine Historical Landslide Events:")
    print(f"  • Historical Agreement Accuracy: {hist_acc:.2%}")

    # Save best model
    joblib.dump(best_model, MODEL_PATH)
    print(f"\nSaved Best Model ({best_name}) to: {MODEL_PATH}")

    # Build versioning metadata
    metadata = {
        "model_version": "v2.1.0",
        "trained_at": datetime.utcnow().isoformat(),
        "best_model_architecture": best_name,
        "features": FEATURES,
        "classes": CLASSES,
        "comparison_metrics": results,
        "feature_importances": feat_imp,
        "historical_benchmark": {
            "sample_size": len(hist_df),
            "accuracy": float(hist_acc),
            "source": "Geological Survey of India (GSI) & NASA GLC Records"
        }
    }

    with open(META_PATH, "w") as f:
        json.dump(metadata, f, indent=2)
    print(f"Saved Model Metadata to: {META_PATH}")

    return best_model, metadata


if __name__ == "__main__":
    train_and_compare_models()
