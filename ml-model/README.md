<div align="center">

<img src="https://readme-typing-svg.demolab.com?font=Fira+Code&size=32&duration=3000&pause=1000&color=00C2CB&center=true&vCenter=true&width=700&lines=Drive-SecureX+ML;CAN+Bus+Intrusion+Detection+System;Powered+by+Machine+Learning+%F0%9F%9A%97" alt="Typing SVG" />

<br/>

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![XGBoost](https://img.shields.io/badge/XGBoost-Classifier-EB5B25?style=for-the-badge&logo=xgboost&logoColor=white)
![Scikit-learn](https://img.shields.io/badge/Scikit--learn-ML-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-Data-150458?style=for-the-badge&logo=pandas&logoColor=white)
![NumPy](https://img.shields.io/badge/NumPy-Array-013243?style=for-the-badge&logo=numpy&logoColor=white)

![Status](https://img.shields.io/badge/status-active-success?style=flat-square)
![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)
![Made with Love](https://img.shields.io/badge/made%20with-%E2%9D%A4-red?style=flat-square)

</div>

<br/>

<p align="center">
<img src="https://user-images.githubusercontent.com/74038190/212284100-561aa473-3905-4a80-b561-0d28506553ee.gif" width="100%">
</p>

## 🚗 About the Project

**Drive-SecureX ML** is the machine learning core of **Drive-SecureX**, an Intrusion Detection System (IDS) built to detect cyber attacks on the **CAN Bus network** — the backbone communication protocol of modern vehicles. This module handles everything from raw CAN traffic to real-time-ready attack classification, and validates the trained model on three real production vehicles without retraining.

<br/>

## ✨ Features

<table align="center">
<tr>
<td align="center" width="200">🧹<br/><b>Data Preprocessing</b><br/><sub>Cleaning & structuring raw CAN traffic</sub></td>
<td align="center" width="200">🧪<br/><b>Feature Engineering</b><br/><sub>6 transfer-safe features</sub></td>
<td align="center" width="200">🤖<br/><b>Model Training</b><br/><sub>4 classifiers benchmarked</sub></td>
<td align="center" width="200">🔁<br/><b>Cross-Vehicle Validation</b><br/><sub>3 real vehicles</sub></td>
</tr>
</table>

### 🧪 The six transfer-safe features

`ΔT_global` · `ΔT_same_id` · `ΔT_ratio` · `H_ID` (CAN ID Shannon entropy) · `PCR` (Payload Change Rate) · `ΔDLC` (DLC deviation)

These measure *how* traffic changes (timing, identifier diversity, payload variation) rather than vehicle-specific identifiers or raw payload bytes, which is what makes them transfer across vehicles.

### 🧠 Classifiers

| Model | Icon | Role |
|---|---|---|
| **XGBoost** | 🚀 | Selected model — best accuracy/latency/transfer balance |
| **LightGBM** | 🌿 | Gradient-boosting baseline |
| **Decision Tree (DT)** | 🌳 | Interpretable baseline |
| **LinearSVM** | 📐 | Margin-based linear baseline |

> K-Nearest Neighbors (KNN) was also evaluated but screened out before cross-vehicle testing: its instance-based inference (~17.5 µs/frame, and >370 µs/frame with the full feature set) is too slow for a high-throughput bus.

<br/>

## 📊 Results

<div align="center">

| Dataset | Role | Accuracy | Macro-F1 |
|---|---|---|---|
| 🗄️ **CAN-DSX** (ICSim) | Train / held-out test | **99.84%** | 0.993 |
| 🚙 **Kia Soul** (HCRL Car-Hacking) | Cross-vehicle transfer | **99.05%** | 0.961 |
| 🚗 **Chevrolet Spark** (HCRL Survival) | Held-out | **98.70%** | 0.948 |
| 🚘 **Hyundai** (HCRL Challenge 2020) | Held-out | **97.61%** | 0.713 |

</div>

- 5-fold purged cross-validation macro-F1: **0.993 ± 0.0003**
- False-positive rate: **< 0.31%** on every dataset; leave-one-scenario-out mean FPR **0.001%**
- End-to-end latency: **≈ 21 µs / frame** (18.47 µs feature engineering + 2.91 µs model) on a standardized cloud CPU

> **Note on Hyundai:** its lower macro-F1 reflects a *masquerade* attack — fuzzing injected into legitimate identifiers with valid payloads. Change-based features cannot detect this class (fuzzing recall ≈ 0.10), which is an honest limitation addressed as future work (value-range features), not a false-alarm problem (its FPR stays at 0.11%).

<br/>

## 📂 Datasets

<div align="center">

| Dataset | Source | Purpose |
|---|---|---|
| 🗄️ **CAN-DSX** | ICSim (this work) | Train / Test |
| 🚙 **Kia Soul** | HCRL Car-Hacking | Cross-vehicle transfer (configuration) |
| 🚘 **Hyundai** | HCRL Car-Hacking Challenge 2020 | Held-out validation |
| 🚗 **Chevrolet Spark** | HCRL Survival Analysis | Held-out validation |

</div>

<br/>

## 🛠️ Tech Stack

<div align="center">

![Python](https://skillicons.dev/icons?i=python)
&nbsp;
<img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/pandas/pandas-original.svg" width="48" title="Pandas"/>
&nbsp;
<img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/numpy/numpy-original.svg" width="48" title="NumPy"/>
&nbsp;
<img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/scikitlearn/scikitlearn-original.svg" width="48" title="Scikit-learn"/>
&nbsp;
<img src="https://raw.githubusercontent.com/devicons/devicon/master/icons/matplotlib/matplotlib-original.svg" width="48" title="Matplotlib"/>

</div>

<br/>

## 🔄 Workflow

```mermaid
flowchart TD
    A([📦 CAN-DSX Dataset]) --> B[🧹 Preprocessing]
    B --> C[🧪 Feature Engineering & Ablation<br/><i>candidate features → 6 transfer-safe</i>]
    C --> D[✂️ Chronological Split + Purged CV]
    D --> E{🤖 Train Models}
    E --> F1[🚀 XGBoost]
    E --> F2[🌿 LightGBM]
    E --> F3[🌳 Decision Tree]
    E --> F4[📐 LinearSVM]
    F1 --> G[📈 Model Evaluation]
    F2 --> G
    F3 --> G
    F4 --> G
    G --> H([🚙 Cross-Vehicle Validation<br/>Kia Soul · Hyundai · Chevrolet Spark])

    style A fill:#00C2CB,stroke:#00838a,color:#fff
    style H fill:#00C2CB,stroke:#00838a,color:#fff
    style E fill:#f4f4f4,stroke:#999
    style G fill:#ffe6a7,stroke:#cc9900
    style F1 fill:#ffd6d6,stroke:#cc3b3b
    style F2 fill:#d6f5d6,stroke:#3ba33b
    style F3 fill:#d6e4ff,stroke:#3b6bcc
    style F4 fill:#fff2cc,stroke:#cca300
```

<br/>

<p align="center">
<img src="https://user-images.githubusercontent.com/74038190/212284158-e840e285-664b-44d7-b79b-e264b5e54825.gif" width="100%">
</p>

<div align="center">

### 🚀 Get Started

```bash
git clone https://github.com/your-username/drive-securex-ml.git
cd drive-securex-ml
pip install -r requirements.txt
```

<br/>

⭐ **If this project helped you, consider giving it a star!** ⭐

</div>
