import os
import math
from collections import deque, Counter
import numpy as np
import pandas as pd
from sklearn.preprocessing import LabelEncoder
from sklearn.metrics import classification_report, confusion_matrix, f1_score
from xgboost import XGBClassifier

# ==============================================================================
# 1. CONFIGURATION & SCHEMA
# ==============================================================================
BASE_PATH = "/kaggle/input/datasets/rowan00omar/processed-scenarios-final"
FILES = {
    "Idle": "idle_postprocessed.csv",
    "High Speed": "high_speed_postprocessed.csv",
    "Low Speed": "low_speed_postprocessed.csv",
    "Open Doors": "open_doors_postprocessed.csv",
    "DoS": "dos_postprocessed.csv",
    "Fuzz": "fuzzing_postprocessed.csv",
}

BYTE_COLS = [f"byte{i}" for i in range(1, 9)]

FINAL_SET_6 = [
    "delta_t_global",
    "delta_t_same_id",
    "delta_t_ratio",
    "can_id_entropy",
    "payload_change_rate",
    "dlc_deviation",
]

W_ENT = 120
W_PCR = 10
W_DLC = 10
PURGE_GAP = max(W_ENT, W_PCR, W_DLC)  # 120 frames


# ==============================================================================
# 2. PARSING HELPERS (HANDLES HEX / DECIMAL / CASE DIFFERENCES)
# ==============================================================================
def _parse_hex_id(val) -> int:
    s = str(val).strip().lower().replace("0x", "")
    return int(s, 16)


def _parse_byte(val) -> int:
    if pd.isna(val):
        return 0
    s = str(val).strip().lower().replace("0x", "")
    if not s or s == "nan":
        return 0
    try:
        v = int(s, 16)
    except ValueError:
        v = int(float(s))
    return max(0, min(255, v))


# ==============================================================================
# 3. CAUSAL PER-SESSION FEATURE EXTRACTION (FINAL_SET_6)
# ==============================================================================
def extract_session_features(
    raw_df: pd.DataFrame,
    session_name: str,
    w_ent: int = W_ENT,
    w_pcr: int = W_PCR,
    w_dlc: int = W_DLC,
    drop_warmup: bool = True,
    eps: float = 1e-6,
) -> pd.DataFrame:
    """
    Standardizes schema and causally computes FINAL_SET_6 within a single
    continuous recording session. Identical logic is used for offline training
    and online inference.
    """
    df = raw_df.copy()
    df.columns = [c.strip().lower() for c in df.columns]

    # Chronological sort (mergesort preserves bus arrival order on timestamp ties)
    df["timestamp"] = pd.to_numeric(df["timestamp"], errors="coerce")
    df = (
        df.dropna(subset=["timestamp"])
        .sort_values("timestamp", kind="mergesort")
        .reset_index(drop=True)
    )

    df["can_id_int"] = df["can_id"].apply(_parse_hex_id)
    df["dlc_clean"] = pd.to_numeric(df["dlc"], errors="coerce").fillna(8).astype(int)

    # Parse payload bytes into canonical integer tuples (0..255)
    parsed_bytes = [df[c].apply(_parse_byte).to_numpy() for c in BYTE_COLS]
    payload_tuples = list(zip(*parsed_bytes))

    # Temporal features (first-seen same-ID delta_t stays NaN, never 0.0)
    df["delta_t_global"] = df["timestamp"].diff().clip(lower=0.0)
    df["delta_t_same_id"] = df.groupby("can_id_int")["timestamp"].diff().clip(lower=0.0)
    df["delta_t_ratio"] = df["delta_t_global"] / (df["delta_t_same_id"] + eps)

    can_ids = df["can_id_int"].to_numpy()
    dlcs = df["dlc_clean"].to_numpy()
    n = len(df)

    id_window, id_counts = deque(maxlen=w_ent), Counter()
    per_id_last_pay = {}
    per_id_changes = {}
    per_id_dlc_win = {}
    per_id_dlc_counts = {}

    h_id_arr = np.full(n, np.nan, dtype=np.float32)
    pcr_arr = np.full(n, np.nan, dtype=np.float32)
    dlc_dev_arr = np.full(n, np.nan, dtype=np.float32)

    for i in range(n):
        cid = can_ids[i]
        pay = payload_tuples[i]
        dlc = dlcs[i]

        # 1. Causal Unigram CAN ID Entropy
        if len(id_window) == w_ent:
            old_id = id_window[0]
            id_counts[old_id] -= 1
            if id_counts[old_id] == 0:
                del id_counts[old_id]
        id_window.append(cid)
        id_counts[cid] += 1
        if len(id_window) == w_ent:
            h_id_arr[i] = -sum(
                (c / w_ent) * math.log2(c / w_ent) for c in id_counts.values()
            )

        # 2. Causal Per-ID Payload Change Rate (w_pcr - 1 transitions)
        if cid in per_id_last_pay:
            changed = 1 if pay != per_id_last_pay[cid] else 0
            dq = per_id_changes[cid]
            dq.append(changed)
            pcr_arr[i] = sum(dq) / len(dq)
        else:
            per_id_changes[cid] = deque(maxlen=max(1, w_pcr - 1))
        per_id_last_pay[cid] = pay

        # 3. Causal Per-ID DLC Deviation vs. Historical Sliding Window Mode
        if cid in per_id_dlc_win:
            dlc_dq = per_id_dlc_win[cid]
            dlc_cnt = per_id_dlc_counts[cid]
            mode_dlc = dlc_cnt.most_common(1)[0][0]
            dlc_dev_arr[i] = abs(dlc - mode_dlc)

            if len(dlc_dq) == w_dlc:
                old_dlc = dlc_dq[0]
                dlc_cnt[old_dlc] -= 1
                if dlc_cnt[old_dlc] == 0:
                    del dlc_cnt[old_dlc]
            dlc_dq.append(dlc)
            dlc_cnt[dlc] += 1
        else:
            per_id_dlc_win[cid] = deque([dlc], maxlen=w_dlc)
            per_id_dlc_counts[cid] = Counter({dlc: 1})

    df["can_id_entropy"] = h_id_arr
    df["payload_change_rate"] = pcr_arr
    df["dlc_deviation"] = dlc_dev_arr
    df["session"] = session_name

    keep_cols = FINAL_SET_6 + ["session"]
    if "label" in df.columns:
        df["label"] = df["label"].astype(str).str.strip().str.lower()
        keep_cols.append("label")

    out = df[keep_cols]
    if drop_warmup:
        out = out.iloc[w_ent:].reset_index(drop=True)
    return out


# ==============================================================================
# 4. LEAK-FREE SPLITTING & PURGED K-FOLD
# ==============================================================================
def purged_chronological_split(
    session_dfs: dict[str, pd.DataFrame],
    test_ratio: float = 0.20,
    purge_gap: int = PURGE_GAP,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """
    Splits each session chronologically (first 80% train, last 20% test) with a
    `purge_gap` buffer so zero test windows overlap with training frames.

    For attack sessions where the injection stops before the end of the file,
    the 80/20 split is anchored on the active attack span [first_atk, last_atk]
    so both Train and Test contain a contiguous chronological slice of the attack.
    """
    train_sessions = {}
    test_parts = []

    for name, sdf in session_dfs.items():
        atk_mask = sdf["label"] != "normal"

        if atk_mask.any():
            atk_indices = np.flatnonzero(atk_mask.to_numpy())
            first_atk, last_atk = int(atk_indices[0]), int(atk_indices[-1])
            cut = first_atk + int((last_atk - first_atk + 1) * (1.0 - test_ratio))
        else:
            cut = int(len(sdf) * (1.0 - test_ratio))

        train_sessions[name] = sdf.iloc[:cut].reset_index(drop=True)
        test_parts.append(sdf.iloc[cut + purge_gap :].reset_index(drop=True))

    test_df = pd.concat(test_parts, ignore_index=True)
    return train_sessions, test_df
    

def purged_scenario_kfold(
    train_session_dfs: dict[str, pd.DataFrame],
    n_splits: int = 5,
    purge_gap: int = PURGE_GAP,
):
    """
    Contiguous chronological K-Fold across every session with a `purge_gap`
    buffer at every Train <-> Val boundary.
    """
    scenario_blocks = {
        name: [sdf.iloc[idx] for idx in np.array_split(np.arange(len(sdf)), n_splits)]
        for name, sdf in train_session_dfs.items()
    }

    for fold in range(n_splits):
        train_parts, val_parts = [], []
        for name, blocks in scenario_blocks.items():
            for b_idx, block in enumerate(blocks):
                if b_idx == fold:
                    val_parts.append(block.iloc[purge_gap:] if b_idx > 0 else block)
                else:
                    train_parts.append(
                        block.iloc[purge_gap:] if b_idx == fold + 1 else block
                    )

        train_df = pd.concat(train_parts, ignore_index=True)
        val_df = pd.concat(val_parts, ignore_index=True)
        yield (
            fold,
            train_df[FINAL_SET_6],
            train_df["label"],
            val_df[FINAL_SET_6],
            val_df["label"],
        )


# ==============================================================================
# 5. EXECUTION: EXTRACT -> CV -> FINAL TRAIN -> HELD-OUT TEST
# ==============================================================================
def build_xgb_model() -> XGBClassifier:
    return XGBClassifier( 
        n_estimators=320,
        max_depth=3,
        learning_rate=0.05,
        min_child_weight=10,
        gamma=3,
        subsample=0.7,
        colsample_bytree=0.7,
        reg_alpha=2,
        reg_lambda=5,
        tree_method="hist",
        objective="multi:softprob",
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=-1
    )

if __name__ == "__main__":
    # Step 1: Extract features per session independently
    session_dfs = {}
    for session_name, fname in FILES.items():
        raw = pd.read_csv(os.path.join(BASE_PATH, fname))
        session_dfs[session_name] = extract_session_features(raw, session_name)
        print(f"Loaded {session_name:12s}: {len(session_dfs[session_name]):,} rows")

    # Step 2: Hold out the final 20% (minus 120-frame purge buffer) as final Test
    train_sessions, test_df = purged_chronological_split(
        session_dfs, test_ratio=0.20, purge_gap=PURGE_GAP
    )

    label_encoder = LabelEncoder()
    all_train_df = pd.concat(train_sessions.values(), ignore_index=True)
    label_encoder.fit(all_train_df["label"])
    
    print("Train counts:\n", all_train_df["label"].value_counts())
    print("\nTest counts:\n", test_df["label"].value_counts())
    
    total_rows = len(all_train_df) + len(test_df)
    print(f"Overall Train/Test: {len(all_train_df)/total_rows:.1%} / {len(test_df)/total_rows:.1%}")
    for lbl in ["normal", "dos", "fuzz"]:
        tr_n = (all_train_df["label"] == lbl).sum()
        te_n = (test_df["label"] == lbl).sum()
        print(f"{lbl:8s} -> Train: {tr_n:,} ({tr_n/(tr_n+te_n):.1%}) | Test: {te_n:,} ({te_n/(tr_n+te_n):.1%})")
        
    # Step 3: 5-Fold Purged Cross-Validation on Train only
    cv_macro_f1 = []
    for fold, X_tr, y_tr_str, X_va, y_va_str in purged_scenario_kfold(
        train_sessions, n_splits=5, purge_gap=PURGE_GAP
    ):
        y_tr = label_encoder.transform(y_tr_str)
        y_va = label_encoder.transform(y_va_str)

        clf = build_xgb_model()
        clf.fit(X_tr, y_tr)
        preds = clf.predict(X_va)

        score = f1_score(y_va, preds, average="macro")
        cv_macro_f1.append(score)
        print(f"Fold {fold + 1}/5 | Val Macro-F1: {score:.4f}")

    print(
        f"\n5-Fold Purged CV Macro-F1: {np.mean(cv_macro_f1):.4f} +/- {np.std(cv_macro_f1):.4f}"
    )

    # Step 4: Train final model on full Train set & evaluate once on Held-Out Test
    X_train = all_train_df[FINAL_SET_6]
    y_train = label_encoder.transform(all_train_df["label"])

    X_test = test_df[FINAL_SET_6]
    y_test = label_encoder.transform(test_df["label"])

    final_model = build_xgb_model()
    final_model.fit(X_train, y_train)

    import json, xgboost, sklearn, sys

    final_model.save_model("fuzz_mixed_0p3_final.json")
    
    label_map = {c: int(i) for i, c in enumerate(label_encoder.classes_)}
    
    config = {
        "model_file": "fuzz_mixed_0p3_final.json",
        "features": list(FINAL_SET_6),
        "label_map": label_map,
        "windows": {"W_ENT": W_ENT, "W_PCR": W_PCR, "W_DLC": W_DLC, "PURGE_GAP": PURGE_GAP},
        "fuzz": {"type": "mixed", "legit_id_frac": 0.5, "seed": 42},
        "hyperparams": final_model.get_params(),
        # "versions": {"xgboost": xgboost.version,
        #      "sklearn": sklearn.version,
        #      "python": sys.version.split()[0]},
    }
    with open("fuzz_mixed_0p3_config.json", "w") as f:
        json.dump(config, f, indent=2, default=str)
    
    print("saved:", config["model_file"], "+ config")
    print("label_map:", label_map)

    test_preds = final_model.predict(X_test)
    print("\n=== Held-Out Test Set Performance ===")
    print(
        classification_report(
            y_test, test_preds, target_names=label_encoder.classes_, digits=4
        )
    )
    print("Confusion Matrix:\n", confusion_matrix(y_test, test_preds))



import numpy as np, pandas as pd
from sklearn.metrics import f1_score

NORMAL_SCENARIOS = ["Idle", "Low Speed", "High Speed", "Open Doors"]  # Normal Scenario files

def leave_one_scenario_out(session_dfs, label_encoder, purge_gap=PURGE_GAP, test_ratio=0.20):
    """
        For each normal scenario: hold it out completely from training, and test on it.
        Attacks (dos/fuzz) remain in training, split chronologically 80/20 within their respective files.
        Measures FPR on unseen driving behavior.
    """
    NORMAL = int(np.where(label_encoder.classes_ == "normal")[0][0])
    rows = []

    for held in NORMAL_SCENARIOS:
        train_parts, held_df = [], session_dfs[held]

        for name, sdf in session_dfs.items():
            if name == held:
                continue
            atk = (sdf["label"] != "normal")
            if atk.any():
                
                idx = np.flatnonzero(atk.to_numpy())
                cut = idx[0] + int((idx[-1] - idx[0] + 1) * (1 - test_ratio))
                train_parts.append(sdf.iloc[:cut])
            else:
                
                train_parts.append(sdf)

        train_df = pd.concat(train_parts, ignore_index=True)

        clf = build_xgb_model()
        clf.fit(train_df[FINAL_SET_6], label_encoder.transform(train_df["label"]))

        
        p = clf.predict(held_df[FINAL_SET_6])
        fpr = (p != NORMAL).mean()
        to_fuzz = (p == int(np.where(label_encoder.classes_ == "fuzz")[0][0])).mean()
        to_dos  = (p == int(np.where(label_encoder.classes_ == "dos")[0][0])).mean()
        rows.append({"held_out": held, "n": len(held_df),
                     "FPR%": round(100*fpr, 2),
                     "→fuzz%": round(100*to_fuzz, 2),
                     "→dos%": round(100*to_dos, 2)})
        print(f"[{held}] FPR = {100*fpr:.2f}%")

    res = pd.DataFrame(rows)
    print("\n" + res.to_string(index=False))
    print(f"\nMean FPR: {res['FPR%'].mean():.2f}% ± {res['FPR%'].std():.2f}%")
    return res

loso_res = leave_one_scenario_out(session_dfs, label_encoder)
print(loso_res)


import os
import glob
import numpy as np
import pandas as pd
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    accuracy_score,
    f1_score,
    roc_auc_score,
)

# ==============================================================================
# 1. SHARED HELPERS (LABEL NORMALIZATION & EVALUATION)
# ==============================================================================
LABEL_MAP = {
    "normal": "normal",
    "attackfree": "normal",
    "attack_free": "normal",
    "r": "normal",
    "dos": "dos",
    "flooding": "dos",
    "fuzz": "fuzz",
    "fuzzy": "fuzz",
    "fuzzing": "fuzz",
    "malf": "malf",
    "malfunction": "malf",
}


def normalize_labels(series: pd.Series) -> pd.Series:
    s = series.astype(str).str.strip().str.lower()
    return s.map(lambda x: LABEL_MAP.get(x, x))


def evaluate_3class(
    df_feat: pd.DataFrame,
    model,
    label_encoder,
    feature_cols: list[str],
    dataset_name: str,
):
    X = df_feat[feature_cols]
    y_true = label_encoder.transform(df_feat["label"])
    y_pred = model.predict(X)

    acc = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, average="macro")
    print(f"\n==================== {dataset_name} ====================")
    print(f"Samples: {len(df_feat):,} | Accuracy: {acc:.4f} | Macro-F1: {macro_f1:.4f}")
    print(
        classification_report(
            y_true, y_pred, target_names=label_encoder.classes_, digits=4
        )
    )
    print("Confusion Matrix:\n", confusion_matrix(y_true, y_pred))


# ==============================================================================
# 2. KIA SOUL (HCRL 2019: 3 SEPARATE FILES -> EXTRACT PER FILE -> CONCAT)
# ==============================================================================
def load_kia_soul_features(data_dir: str) -> pd.DataFrame:
    files = [
        ("KiaSoul_AttackFree", os.path.join(data_dir, "Attack_free_KIA_Soul_train.csv"), None),
        ("KiaSoul_DoS", os.path.join(data_dir, "Flooding_KIA_Soul_train.csv"), "dos"),
        ("KiaSoul_Fuzzy", os.path.join(data_dir, "Fuzzy_KIA_Soul_train.csv"), "fuzz"),
    ]

    feat_parts = []
    for session_name, filepath, attack_label in files:
        if not os.path.exists(filepath):
            raise FileNotFoundError(filepath)

        if attack_label is None:
            raw = pd.read_csv(
                filepath, header=None, names=["timestamp", "can_id", "dlc", "payload"]
            )
            raw["label"] = "normal"
        else:
            raw = pd.read_csv(
                filepath,
                header=None,
                names=["timestamp", "can_id", "dlc", "payload", "flag"],
            )
            raw = raw.dropna(subset=["flag"]).copy()
            raw["label"] = np.where(
                raw["flag"].astype(str).str.strip().str.upper() == "T",
                attack_label,
                "normal",
            )

        # Split space-delimited hex payload safely (handles empty/NaN payloads for DLC=0)
        pay = raw["payload"].fillna("").astype(str).str.strip().str.split(expand=True)
        pay = pay.iloc[:, :8]
        while pay.shape[1] < 8:
            pay[pay.shape[1]] = "00"
        pay.columns = BYTE_COLS
        pay = pay.fillna("00").replace("", "00")

        clean_session = pd.concat(
            [raw[["timestamp", "can_id", "dlc"]], pay, raw[["label"]]], axis=1
        )
        # Causal feature extraction strictly within this single capture file
        feat_parts.append(extract_session_features(clean_session, session_name))

    return pd.concat(feat_parts, ignore_index=True)


# ==============================================================================
# 3. HYUNDAI (HCRL 2020: SCHEMA NORMALIZATION + GAP-AWARE EXTRACTION)
# ==============================================================================
def load_hyundai_features(csv_path: str, gap_threshold_sec: float = 1.0) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    df.columns = [c.strip() for c in df.columns]

    col_rename = {
        "Timestamp": "timestamp",
        "CAN ID": "can_id",
        "Arbitration_ID": "can_id",
        "DLC": "dlc",
        "Label": "label",
        "Class": "label",
    }
    for i in range(8):
        col_rename[f"DATA[{i}]"] = f"byte{i + 1}"
    df = df.rename(columns=col_rename)

    df["label"] = normalize_labels(df["label"])
    df = df[df["label"].isin(["normal", "dos", "fuzz"])].reset_index(drop=True)

    # Split into continuous sessions if a session column or >1.0s capture gap exists
    if "session" in df.columns:
        groups = df.groupby("session", sort=False)
    else:
        dt = pd.to_numeric(df["timestamp"], errors="coerce").diff().fillna(0.0)
        seg_id = (dt > gap_threshold_sec).cumsum()
        groups = df.groupby(seg_id, sort=False)

    feat_parts = []
    for seg_idx, seg_df in groups:
        if len(seg_df) > W_ENT:
            feat_parts.append(
                extract_session_features(seg_df.copy(), f"Hyundai_seg_{seg_idx}")
            )

    return pd.concat(feat_parts, ignore_index=True)


# ==============================================================================
# 4. CHEVROLET SPARK (SURVIVAL FORMAT .TXT: SEEN 3-CLASS + UNSEEN MALFUNCTION)
# ==============================================================================
def load_survival_txt(filepath: str, attack_label: str) -> pd.DataFrame:
    rows = []
    with open(filepath, "r") as f:
        for line in f:
            p = line.strip().split(",")
            if len(p) < 4:
                continue
            dlc = int(p[2])
            data = [b.strip().upper() for b in p[3 : 3 + dlc]]
            data += ["00"] * (8 - len(data))
            flag = p[-1].strip().upper()
            label = attack_label if flag == "T" else "normal"
            rows.append([float(p[0]), p[1].strip(), dlc] + data[:8] + [label])

    cols = ["timestamp", "can_id", "dlc"] + BYTE_COLS + ["label"]
    return pd.DataFrame(rows, columns=cols)


def load_spark_features(spark_dir: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    txt_files = sorted(glob.glob(os.path.join(spark_dir, "**", "*.txt"), recursive=True))
    seen_parts = []
    malf_parts = []

    for fp in txt_files:
        fname = os.path.basename(fp).lower()
        if "flood" in fname or "dos" in fname:
            raw = load_survival_txt(fp, "dos")
            seen_parts.append(extract_session_features(raw, f"Spark_{fname}"))
        elif "fuzz" in fname:
            raw = load_survival_txt(fp, "fuzz")
            seen_parts.append(extract_session_features(raw, f"Spark_{fname}"))
        elif "malf" in fname:
            raw = load_survival_txt(fp, "malf")
            malf_parts.append(extract_session_features(raw, f"Spark_{fname}"))

    df_seen = pd.concat(seen_parts, ignore_index=True) if seen_parts else pd.DataFrame()
    df_malf = pd.concat(malf_parts, ignore_index=True) if malf_parts else pd.DataFrame()
    return df_seen, df_malf


def evaluate_spark_unseen_malf(
    df_malf: pd.DataFrame, model, label_encoder, feature_cols: list[str]
):
    X = df_malf[feature_cols]
    y_true_bin = (df_malf["label"] == "malf").astype(int).to_numpy()

    normal_idx = int(np.where(label_encoder.classes_ == "normal")[0][0])
    probs = model.predict_proba(X)
    anomaly_score = 1.0 - probs[:, normal_idx]
    y_pred_bin = (model.predict(X) != normal_idx).astype(int)

    acc = accuracy_score(y_true_bin, y_pred_bin)
    auc = roc_auc_score(y_true_bin, anomaly_score)
    print("\n==================== Chevrolet Spark (Unseen Malfunction - Binary) ====================")
    print(f"Samples: {len(df_malf):,} | Binary Accuracy: {acc:.4f} | ROC-AUC: {auc:.4f}")
    print(
        classification_report(
            y_true_bin, y_pred_bin, target_names=["normal", "unseen_malf"], digits=4
        )
    )
    print("Confusion Matrix:\n", confusion_matrix(y_true_bin, y_pred_bin))


# ==============================================================================
# 5. RUN BENCHMARKS
# ==============================================================================
KIA_DIR = "/kaggle/input/datasets/rowan00omar/kia-soul-challenge-link"
HYUNDAI_CSV = "/kaggle/input/datasets/rowan00omar/car-hacking-challenge-dataset-rev20mar2021-hyundai/Car_Hacking_Challenge_Dataset_rev20Mar2021_Hyundai.csv"
SPARK_DIR = "/kaggle/input/datasets/rowan00omar/chevorlet-spark"

# Evaluate using the exact feature list `final_model` was trained on FINAL_SET_6
ACTIVE_FEATURES = FINAL_SET_6

df_ks_feat = load_kia_soul_features(KIA_DIR)
evaluate_3class(df_ks_feat, final_model, label_encoder, ACTIVE_FEATURES, "Kia Soul")

df_hynd_feat = load_hyundai_features(HYUNDAI_CSV)
evaluate_3class(df_hynd_feat, final_model, label_encoder, ACTIVE_FEATURES, "Hyundai (Zero-Shot)")

df_sp_seen, df_sp_malf = load_spark_features(SPARK_DIR)
if not df_sp_seen.empty:
    evaluate_3class(
        df_sp_seen, final_model, label_encoder, ACTIVE_FEATURES, "Chevrolet Spark Seen (DoS + Fuzzy)"
    )
if not df_sp_malf.empty:
    evaluate_spark_unseen_malf(df_sp_malf, final_model, label_encoder, ACTIVE_FEATURES)