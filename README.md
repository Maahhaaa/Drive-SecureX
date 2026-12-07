# DriveSecureX (DSX)

Real-time Machine Learning-based Intrusion Detection System for Vehicle CAN Bus Networks

DriveSecureX is a full-stack cybersecurity system that detects and responds to cyberattacks on the vehicle Controller Area Network (CAN) bus in real time. Since the CAN protocol was designed without built-in encryption or authentication, it remains highly vulnerable to attacks — DSX addresses this gap end-to-end, from traffic simulation to a live mobile alert system.

Graduation project — Electrical Engineering Department (Computer and Systems Section), Faculty of Engineering, Aswan University, July 2026. Developed at the Computer and Artificial Intelligence Research Center (CAIR).

---

## 📖 Overview

Using the Instrument Cluster Simulator (ICSim), DSX injects and captures realistic Denial of Service (DoS) and Fuzzing attacks alongside normal CAN traffic to build a labeled dataset (CAN-DSX). This data is used to train a machine learning model that classifies each CAN frame as normal or malicious. The model is served through a REST API and consumed by a Flutter mobile app that continuously monitors live CAN traffic, alerts the driver of detected threats, and can trigger a block response. Generalization is validated on three real production vehicles from the public HCRL datasets (Kia Soul, Hyundai, Chevrolet Spark) without retraining.

## ⚙️ System Pipeline

```
ICSim (CAN Simulator) → Preprocessing & Feature Engineering →
XGBoost Classifier → REST API Backend → Flutter Mobile App
```

## 📊 Key Results

| Metric | Result |
|---|---|
| Classification accuracy (CAN-DSX held-out test) | 99.84% (XGBoost), macro-F1 0.993 |
| 5-fold purged cross-validation (macro-F1) | 0.993 ± 0.0003 |
| Cross-vehicle generalization (real HCRL vehicles) | Kia Soul 99.05% · Chevrolet Spark 98.70% · Hyundai 97.61% |
| False-positive rate (all datasets) | < 0.31% |
| End-to-end detection latency | ≈ 21 µs per CAN frame (18.47 µs feature engineering + 2.91 µs model) |

Numbers are for the six-feature XGBoost model trained on classic random-identifier fuzzing. Latency was measured in batch on a standardized cloud CPU (Kaggle); per-frame latency on embedded hardware is future work.

## 📂 Repository Structure

```
Drive-SecureX/
├── ml-model/    # CAN traffic preprocessing, feature engineering, and XGBoost model training
├── server/      # REST API backend serving detection results to the mobile app
└── mobile-app/  # Flutter app for live monitoring, alerts, and response
```

Each component has its own README with setup and usage details:
- [ml-model/README.md](./ml-model/README.md)
- [server/README.md](./server/README.md)
- [mobile-app/README.md](./mobile-app/README.md)

## 🚀 Quick Start

1. Set up and run the ML model / detection pipeline — see [ml-model/README.md](./ml-model/README.md)
2. Start the backend server — see [server/README.md](./server/README.md)
3. Run the mobile app and point it at the server — see [mobile-app/README.md](./mobile-app/README.md)

## 🎯 Limitations

- The training data is generated with a simulator (ICSim); real-vehicle deployment is a next step.
- Detection targets DoS and classic (random-identifier) fuzzing. Masquerade-style attacks that inject valid payloads under legitimate identifiers (e.g., the Hyundai fuzzing and Spark malfunction captures) are largely missed, because the features measure how traffic changes rather than whether a value is plausible.
- The mobile app's server hostname is static and must be updated manually if the server changes (see [mobile-app/README.md](./mobile-app/README.md)).

## 🔮 Future Work

- Value-range / identifier-novelty features to detect masquerade attacks.
- Deployment and latency profiling on embedded hardware (e.g., Raspberry Pi via OBD-II).
- Expanded attack coverage: message injection, replay, spoofing, and CAN FD with live injection.
- Dynamic network/hostname discovery for the mobile app.

## 👥 Team

Prepared by: Aya Abdelwahab, Al-zahraa Fathi, Esraa Abdelmonem, Noha Nour El-Din, Maha Mamdouh, Youssef Gamal

Supervised by: Dr. Ghada Abozaid, Dr. Samia Heshmat, Eng. Reda Badry, Eng. Rowan Omar
