import os
import math
from collections import deque, defaultdict
import numpy as np
import pandas as pd

BYTE_COLS = [f"byte{i}" for i in range(1, 9)]


def can_id_to_hex(x) -> str:
    """Normalizes any CAN ID representation ('0x1A4', '1a4', 0, '0') to 3-char lowercase hex."""
    if isinstance(x, (int, np.integer)):
        val = int(x)
    else:
        s = str(x).strip().lower().replace("0x", "")
        val = int(s, 16)
    return f"{val:03x}"


def _parse_byte_cell(x, is_dos_source: bool) -> int:
    """Safely parses a single byte cell (decimal for DoS source, hex for Normal/Fuzz) into [0, 255]."""
    if pd.isna(x):
        return 0
    if isinstance(x, (int, np.integer, float, np.floating)):
        val = int(x)
    else:
        s = str(x).strip().lower().replace("0x", "")
        if s == "" or s == "nan":
            return 0
        if is_dos_source and s.isdigit():
            val = int(s, 10)
        else:
            val = int(s, 16)
    if val < 0 or val > 255:
        raise ValueError(f"Byte value out of [0, 255] range after parsing: {x!r} -> {val}")
    return val


def normalize_bytes_and_schema(df: pd.DataFrame, is_dos_source: bool = False) -> pd.DataFrame:
    """
    1. Standardizes column names, labels, and 3-char lowercase hex CAN IDs.
    2. Preserves raw DLC (or fills NaN with 8 temporarily before fuzz DLC regeneration).
    3. Converts all payload bytes to uniform 2-char uppercase hex ('00'..'FF')
       and enforces zero-padding ('00') for byte positions beyond DLC.
    """
    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]
    df["label"] = df["label"].astype(str).str.strip().str.lower()
    df["can_id"] = df["can_id"].apply(can_id_to_hex)
    df["dlc"] = pd.to_numeric(df["dlc"], errors="coerce").fillna(8).astype(int).clip(0, 8)

    dlcs = df["dlc"].to_numpy()
    for byte_pos, col in enumerate(BYTE_COLS, start=1):
        vals = np.array(
            [_parse_byte_cell(v, is_dos_source=is_dos_source) for v in df[col]],
            dtype=np.int32,
        )
        # Enforce strict zero-padding beyond active DLC
        vals = np.where(byte_pos > dlcs, 0, vals)
        df[col] = pd.Series([f"{v:02X}" for v in vals], index=df.index, dtype=object)

    return df.sort_values("timestamp", kind="mergesort").reset_index(drop=True)


def retime_dos_bursts_variable_rates(
    df: pd.DataFrame,
    dos_label: str = "dos",
    rate_pool_ms: tuple = (0.25, 0.30, 0.35, 0.50),
    rate_weights: tuple = (0.30, 0.35, 0.20, 0.15),
    burst_gap_threshold_sec: float = 0.015,
    min_episode_frames: int = 400,
    max_episode_frames: int = 3000,
    jitter_ratio: float = 0.08,
    micro_stall_prob: float = 0.002,
    min_bus_spacing_sec: float = 2e-6,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Assigns variable burst-level injection intervals (0.25, 0.30, 0.35, 0.50 ms)
    to DoS frames while keeping all interleaved normal frame timestamps untouched
    and resolving 0.0000 ms timestamp ties.
    """
    rng = np.random.default_rng(seed)
    data = df.sort_values("timestamp", kind="mergesort").reset_index(drop=True).copy()

    is_dos = (data["label"] == dos_label).to_numpy()
    dos_df = data[is_dos].copy().reset_index(drop=True)
    norm_df = data[~is_dos].copy().reset_index(drop=True)

    if len(dos_df) == 0:
        return data

    ts_orig = dos_df["timestamp"].to_numpy()
    orig_gaps = np.diff(ts_orig, prepend=ts_orig[0])
    burst_ids = np.cumsum(orig_gaps > burst_gap_threshold_sec)

    burst_slices = []
    for bid in np.unique(burst_ids):
        idx = np.flatnonzero(burst_ids == bid)
        s_idx, e_idx = int(idx[0]), int(idx[-1])
        silence_before = float(ts_orig[s_idx] - ts_orig[s_idx - 1]) if s_idx > 0 else 0.0
        burst_slices.append((s_idx, e_idx, silence_before))

    probs = np.array(rate_weights, dtype=float) / np.sum(rate_weights)
    new_dos_ts = np.empty(len(dos_df), dtype=np.float64)

    current_rate_ms = float(rng.choice(rate_pool_ms, p=probs))
    frames_in_regime = 0
    regime_budget = int(rng.integers(min_episode_frames, max_episode_frames + 1))
    cursor_time = float(ts_orig[0])
    regime_logs = []

    for b_idx, (s_idx, e_idx, silence_before) in enumerate(burst_slices):
        n_b = e_idx - s_idx + 1
        if b_idx > 0:
            cursor_time += silence_before

        if frames_in_regime >= regime_budget and n_b >= 10:
            current_rate_ms = float(rng.choice(rate_pool_ms, p=probs))
            frames_in_regime = 0
            regime_budget = int(rng.integers(min_episode_frames, max_episode_frames + 1))

        target_sec = current_rate_ms / 1000.0
        if n_b == 1:
            new_dos_ts[s_idx] = cursor_time
        else:
            jitter = rng.uniform(1.0 - jitter_ratio, 1.0 + jitter_ratio, size=n_b - 1)
            dts = target_sec * jitter
            stalls = rng.random(n_b - 1) < micro_stall_prob
            dts[stalls] += rng.uniform(0.0008, 0.0018, size=stalls.sum())

            seg_ts = np.empty(n_b, dtype=np.float64)
            seg_ts[0] = cursor_time
            seg_ts[1:] = cursor_time + np.cumsum(dts)
            new_dos_ts[s_idx : e_idx + 1] = seg_ts
            cursor_time = float(seg_ts[-1])

        frames_in_regime += n_b
        regime_logs.append({"Target dt (ms)": current_rate_ms, "Frames": n_b})

    dos_df["timestamp"] = new_dos_ts

    merged = pd.concat([norm_df, dos_df], ignore_index=True)
    merged = merged.sort_values("timestamp", kind="mergesort").reset_index(drop=True)

    ts_final = merged["timestamp"].to_numpy()
    for i in range(1, len(ts_final)):
        if ts_final[i] <= ts_final[i - 1]:
            ts_final[i] = ts_final[i - 1] + min_bus_spacing_sec
    merged["timestamp"] = ts_final

    reg_summary = pd.DataFrame(regime_logs).groupby("Target dt (ms)")["Frames"].agg(["count", "sum"])
    reg_summary["Share (%)"] = (reg_summary["sum"] / len(dos_df) * 100).round(1)
    print("DoS Variable-Rate Timing Regimes:")
    display(reg_summary)

    return merged


def modify_dos_bursts_realistic_mix(
    df: pd.DataFrame,
    dos_label: str = "dos",
    burst_gap_threshold: float = 0.015,
    min_segment_len: int = 3,
    max_segment_len: int = 40,
    zero_payload_prob: float = 0.35,
    repeated_segment_prob: float = 0.35,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Three-way DoS payload mix per burst segment using uniform '00'..'FF' hex strings:
      - zero_payload (35%): all '00' bytes
      - repeated       (35%): repeated non-zero payload & DLC from segment start
      - random       (30%): original random payload retained (with DLC zero-padding)
    """
    rng = np.random.default_rng(seed)
    df = df.reset_index(drop=True).copy()
    df[BYTE_COLS] = df[BYTE_COLS].astype(object)

    dos_mask = (df["label"] == dos_label).to_numpy()
    dos_idx = np.flatnonzero(dos_mask)
    if len(dos_idx) == 0:
        return df

    ts = df["timestamp"].to_numpy()[dos_idx]
    gap = np.diff(ts, prepend=ts[0] - burst_gap_threshold - 1.0)
    burst_id = np.cumsum(gap > burst_gap_threshold)

    byte_arr = df.loc[dos_idx, BYTE_COLS].to_numpy(dtype=object).copy()
    dlc_arr = df.loc[dos_idx, "dlc"].to_numpy().copy()

    n_zero = n_repeated = n_random = 0

    for b in np.unique(burst_id):
        positions = np.flatnonzero(burst_id == b)
        n = len(positions)
        if n < min_segment_len:
            n_random += n
            continue

        pos = 0
        while pos < n:
            seg_len = min(int(rng.integers(min_segment_len, max_segment_len + 1)), n - pos)
            seg_positions = positions[pos : pos + seg_len]

            r = rng.random()
            if r < zero_payload_prob:
                byte_arr[seg_positions] = "00"
                n_zero += len(seg_positions)
            elif r < zero_payload_prob + repeated_segment_prob:
                first = seg_positions[0]
                byte_arr[seg_positions] = byte_arr[first]
                dlc_arr[seg_positions] = dlc_arr[first]
                n_repeated += len(seg_positions)
            else:
                n_random += len(seg_positions)

            pos += seg_len

    # Re-enforce DLC zero-padding across all DoS rows
    for byte_pos in range(1, 9):
        byte_arr[:, byte_pos - 1] = np.where(byte_pos > dlc_arr, "00", byte_arr[:, byte_pos - 1])

    df.loc[dos_idx, BYTE_COLS] = byte_arr
    df.loc[dos_idx, "dlc"] = dlc_arr

    total = max(n_zero + n_repeated + n_random, 1)
    print(f"DoS Payload Mix -> zero: {n_zero:,} ({n_zero/total*100:.1f}%), "
          f"repeated: {n_repeated:,} ({n_repeated/total*100:.1f}%), "
          f"random: {n_random:,} ({n_random/total*100:.1f}%)")
    return df


def compute_id_transition_entropy(id_series: pd.Series, window: int = 196, min_obs: int = 3) -> np.ndarray:
    """Verification check: ensures fuzzing transition entropy stays non-zero (not predictable/collapsed)."""
    ids = id_series.to_numpy()
    n = len(ids)
    out = np.zeros(n, dtype=np.float32)
    win_q = deque()
    pair_counts = defaultdict(lambda: defaultdict(int))
    id_totals = defaultdict(int)

    for i in range(n - 1):
        c_id, n_id = ids[i], ids[i + 1]
        win_q.append((c_id, n_id))
        pair_counts[c_id][n_id] += 1
        id_totals[c_id] += 1

        if len(win_q) > window:
            oc, on = win_q.popleft()
            pair_counts[oc][on] -= 1
            id_totals[oc] -= 1
            if pair_counts[oc][on] == 0:
                del pair_counts[oc][on]
            if id_totals[oc] == 0:
                del id_totals[oc]

        tot = id_totals.get(c_id, 0)
        if tot >= min_obs:
            probs = np.fromiter(pair_counts[c_id].values(), dtype=np.float32) / tot
            out[i] = -np.sum(probs * np.log2(probs + 1e-12))
        else:
            out[i] = -1.0

    out[n - 1] = out[n - 2] if n > 1 else -1.0
    return out


# =========================================================================
# EXECUTE FULL POST-PROCESSING PIPELINE & VERIFY INTEGRITY
# =========================================================================
raw_paths = {
    "Idle": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/idle_labeled.csv", False),
    "Low_Speed": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/low_speed_labeled.csv", False),
    "High_Speed": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/high_speed_labeled.csv", False),
    "Open_Doors": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/open_doors_labeled.csv", False),
    "DoS": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/dos_labeled.csv", True),
    "Fuzzing": ("/kaggle/input/datasets/rowan00omar/new-can-dsx/fuzz_labeled_dataset.csv", False),
}


raw_counts = {}
clean_scenarios = {}
for name, (path, is_dos) in raw_paths.items():
    raw_df = pd.read_csv(path)
    raw_counts[name] = len(raw_df)
    clean_scenarios[name] = normalize_bytes_and_schema(raw_df, is_dos_source=is_dos)

# 1. Retime DoS bursts FIRST, then apply 3-way DoS payload mix using matching 15 ms burst gap
clean_scenarios["DoS"] = retime_dos_bursts_variable_rates(
    clean_scenarios["DoS"],
    rate_pool_ms=(0.25, 0.30, 0.35, 0.50),
    rate_weights=(0.30, 0.35, 0.20, 0.15),
    burst_gap_threshold_sec=0.015,
    seed=42,
)
clean_scenarios["DoS"] = modify_dos_bursts_realistic_mix(
    clean_scenarios["DoS"],
    burst_gap_threshold=0.015,
    seed=42,
)

# 2. Apply 3-tier Fuzzing sophistication mix using the 36 core driving IDs
#    (excludes Open_Doors' exclusive 0x19B so Fold 4 LOSO has zero ID leakage)
core_driving_ref = pd.concat(
    [clean_scenarios[k] for k in ["Idle", "Low_Speed", "High_Speed"]],
    ignore_index=True,
)
clean_scenarios["Fuzzing"] = inject_fuzz_mixed(
    clean_scenarios["Fuzzing"],
    reference_normal_df=core_driving_ref,
    legit_id_frac=0.7,
    seed=42,
)


# 3. Run strict assertions on every post-processed capture and save to disk
os.makedirs("processed_scenarios_mixed_frac_3", exist_ok=True)
print("\n=== FINAL INTEGRITY AUDIT ===")
for name, df_scen in clean_scenarios.items():
    assert len(df_scen) == raw_counts[name], f"Row count mismatch in {name}!"
    assert (df_scen["timestamp"].diff().dropna() >= 0).all(), f"Non-monotonic timestamps in {name}!"
    assert df_scen["can_id"].str.match(r"^[0-9a-f]{3}$").all(), f"Invalid CAN ID format in {name}!"

    dlcs = df_scen["dlc"].to_numpy()
    for byte_pos, col in enumerate(BYTE_COLS, start=1):
        assert df_scen[col].str.match(r"^[0-9A-F]{2}$").all(), f"Invalid hex byte format in {name}.{col}!"
        over_255 = (df_scen[col].apply(lambda x: int(x, 16)) > 255).sum()
        assert over_255 == 0, f"{name}.{col} has {over_255} values > 255!"
        bad_pad = (df_scen.loc[byte_pos > dlcs, col] != "00").sum()
        assert bad_pad == 0, f"{name}.{col} has {bad_pad} non-zero bytes beyond DLC!"

    out_path = f"processed_scenarios_mixed_frac_3/{name.lower()}_postprocessed.csv"
    df_scen.to_csv(out_path, index=False)
    print(f"[OK] {out_path:45s} | rows={len(df_scen):7,d} | unique_ids={df_scen['can_id'].nunique():4d}")

# 4. Verify Fuzzing id_transition_entropy is healthy & non-collapsed (median > 0)
fuzz_df = clean_scenarios["Fuzzing"]
fuzz_ite = compute_id_transition_entropy(fuzz_df["can_id"], window=196)
fuzz_only_ite = fuzz_ite[(fuzz_df["label"] == "fuzz") & (fuzz_ite >= 0)]
print(f"\nFuzzing id_transition_entropy (valid windows) -> median: {np.median(fuzz_only_ite):.4f}, mean: {np.mean(fuzz_only_ite):.4f}")