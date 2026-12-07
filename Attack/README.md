# CAN Bus Attack Simulators & Post-Processing Pipeline (CAN-DSX)

This repository contains the `python-can` attack injection scripts and deterministic post-processing pipeline used to generate and standardize the **CAN-DSX** dataset for evaluating a **Machine Learning-based CAN Intrusion Detection System (IDS)**.

The scripts transmit crafted Classical CAN (ISO 11898-1) frames onto a Linux **SocketCAN** virtual interface (`vcan0`) independently of **ICSim**, modeling an external malicious node or compromised diagnostic device injecting frames alongside background ECU traffic.

---

# Included Attacks

- DoS (Denial of Service)
- Fuzz Attack

---

# Requirements

- Python 3.10+
- Linux
- SocketCAN
- Virtual CAN interface (`vcan0`)

Install dependencies

```bash
pip install python-can numpy pandas
```

---

# Create Virtual CAN Interface

Load the virtual CAN module

```bash
sudo modprobe vcan
```

Create the interface

```bash
sudo ip link add dev vcan0 type vcan
```

Enable the interface

```bash
sudo ip link set up vcan0
```

Verify

```bash
ip link show vcan0
```

---

# 1. DoS Attack Simulator

## Description

The raw DoS script continuously injects CAN frames with a **fixed CAN Identifier (`0x00`)** and random payloads at the highest possible transmission rate to saturate the bus and delay legitimate ECU communication.

In post-processing (`generated_icsim_attack_data_post_processing.py`), DoS bursts are retimed across variable injection rates (`0.25`, `0.30`, `0.35`, `0.50` ms with jitter) and blended into a three-way payload mix (**35%** all-zero `00`, **35%** repeated burst payloads, **30%** random bytes) while keeping interleaved normal frame timestamps intact.

### Characteristics

| Parameter | Value |
|-----------|-------|
| Attack Type | Denial of Service |
| CAN ID | `0x00` (`000`) |
| Payload | Raw: Random (8 Bytes); Post-processed: 35% zero / 35% repeated / 30% random |
| DLC | 8 |
| Transmission Rate | Raw: Maximum possible; Post-processed: Variable bursts (0.25–0.50 ms) |
| Frame Type | Standard (11-bit) |

### Workflow

```text
Generate Payload
        │
        ▼
Create CAN Frame (ID = 0x00)
        │
        ▼
Transmit to vcan0
        │
        ▼
Post-Process (Variable-Rate Retiming & 3-Way Payload Mix)
```

### Run

```bash
python3 dos_attack.py
```

---

# 2. Fuzz Attack Simulator

## Description

The raw Fuzz script injects CAN frames containing randomized payloads and randomized/fixed standard CAN IDs onto `vcan0` to induce unexpected ECU behavior and structural anomalies.

In post-processing (`generated_icsim_attack_data_post_processing.py`), fuzzing frames are standardized into a multi-tier profile referencing the 36 core driving CAN IDs (excluding `Open_Doors`-exclusive `0x19B`) with `DLC`-enforced zero-padding and verified transition entropy.

### Characteristics

| Parameter | Value |
|-----------|-------|
| Attack Type | Fuzz |
| CAN ID | Fixed or Random (`0x000`–`0x7FF`) |
| Payload | Random (0–8 Bytes, zero-padded to 8 bytes) |
| DLC | 0–8 |
| Frame Type | Standard (11-bit) |

### Workflow

```text
Generate Random CAN ID, DLC & Payload
        │
        ▼
Create CAN Frame
        │
        ▼
Transmit to vcan0
        │
        ▼
Post-Process (Schema Normalization & Multi-Tier Fuzzing)
```

### Run

```bash
python3 fuzz_attack.py
```

---

# 3. Dataset Post-Processing (`generated_icsim_attack_data_post_processing.py`)

Normalizes raw scenario captures (`Idle`, `Low_Speed`, `High_Speed`, `Open_Doors`, `DoS`, `Fuzzing`) into a uniform format (`processed_scenarios_mixed_frac_3/*_postprocessed.csv`):

- **Schema & Padding:** Converts CAN IDs to 3-char lowercase hex (`000`–`7ff`), formats payload bytes as 2-char uppercase hex (`00`–`FF`), and enforces `00` padding beyond `DLC`.
- **DoS Retiming & Payload Mix:** Applies variable burst rates (`0.25–0.50` ms) with $2\,\mu\text{s}$ minimum bus spacing and the 35%/35%/30% payload split.
- **Fuzzing & Integrity Audit:** Applies multi-tier fuzzing against the 36 core driving IDs and verifies monotonic timestamps, formatting regexes, DLC padding, and non-collapsed ID transition entropy.

### Run

```bash
python3 generated_icsim_attack_data_post_processing.py
```

---

# Example Output

```text
[+] Starting CAN simulator
[+] Press Ctrl+C to stop

ID=0x00 DATA=[15, 91, 244, 18, 71, 33, 190, 4]
ID=0x00 DATA=[90, 18, 201, 75, 5, 63, 40, 255]
```

Stop the script with

```text
Ctrl + C
```

---

# System Architecture

```text
ICSim (Normal ECU Traffic) ───┐
                              ├──► vcan0 (SocketCAN) ──► Capture & Post-Processing ──► ML IDS
Python Attack Scripts ────────┘
```

---

# Attack Comparison

| Feature | DoS Attack | Fuzz Attack |
|----------|------------|-------------|
| Goal | Saturate the CAN bus | Induce structural & payload anomalies |
| CAN ID | Fixed (`0x000`) | Fixed or random (`0x000`–`0x7FF`) |
| Payload | 35% zero / 35% repeated / 30% random (post-processed) | Random (`00`–`FF`, zero-padded beyond DLC) |
| Transmission Rate | Variable bursts (`0.25–0.50` ms) | High / stochastic |
| Expected Effect | Bus congestion and delayed messages | Unexpected ECU behavior or protocol violations |

---

# Use Cases

- CAN Bus security research
- Intrusion Detection System (IDS) evaluation
- Reproducible dataset generation (`CAN-DSX`)
- ECU robustness testing
- Machine learning experiments
- Cybersecurity demonstrations

---

# Warning

These scripts are intended **only for educational and research purposes**.

Run them only on:

- Virtual CAN interfaces (`vcan0`)
- Laboratory testbeds
- Isolated CAN networks

Running these attacks on production vehicles or operational CAN networks may disrupt vehicle communication and compromise safety.

---

# License

Released for academic research and reproducibility of the **CAN-DSX** dataset and associated CAN Bus Intrusion Detection System (IDS) study.
