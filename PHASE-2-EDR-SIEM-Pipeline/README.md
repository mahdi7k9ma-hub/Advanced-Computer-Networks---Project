# AOC-IDS, Velociraptor, and Wazuh

Phase 2 sends live UDP flow predictions from AOC-IDS and endpoint observations from Velociraptor into Wazuh. A scheduled Wazuh monitor correlates both signals. The lab also tests quarantine and release on a disposable Ubuntu endpoint.

[Final report](AOC-IDS_Phase_2_Final_Report.pdf) · [Evaluation evidence](evidence/README.md) · [Full setup guide](SETUP.md)

## What to install

| Where | Required software |
| --- | --- |
| Ubuntu 26.04 x86-64 host | Git, curl, jq, OpenSSH client, Python 3.14 with venv, Docker Engine, and Docker Compose v2 |
| SIEM on the host | Wazuh **5.0.0 single-node Docker stack**, which includes the manager, indexer, and dashboard |
| EDR on the host | Velociraptor **0.77.6 server** |
| Disposable Ubuntu 24.04 endpoint | Velociraptor **0.77.6 client**, OpenSSH server, Python 3, `tcpdump`, curl, and `nftables` for the response test |
| Host, if creating the endpoint locally | QEMU/KVM, QEMU disk utilities, and `cloud-image-utils` |

The [setup guide](SETUP.md) gives the commands to install and configure these components. The [model setup script](prepare-model.sh) installs CPU PyTorch and the pinned Python dependencies, then fetches the pinned AOC-IDS source file. The folder includes a **275 KiB inference bundle** with the weights, fitted decision rules, and feature scaler used by Phase 2. A fresh setup can run the lab with this folder and the software above. [Model provenance](model/README.md)

## Run the experiment

From the directory containing this README, complete [SETUP.md](SETUP.md) and keep its environment variables in your shell.

```bash
export AOC_PYTHON="$AOC_LAB_DIR/venv/bin/python"
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2

"$AOC_PYTHON" provision.py
"$AOC_PYTHON" check_lab.py
"$AOC_PYTHON" controls.py "$AOC_LAB_DIR/evaluation/monitor-controls.json"
"$AOC_PYTHON" run_lab.py --seed 920251 --per-case 16 --first-port 44300
"$AOC_PYTHON" run_lab.py --seed 920252 --per-case 16 --first-port 44500
```

Each run prints its evidence directory. Substitute those two printed paths for `FIRST_RUN` and `SECOND_RUN`.

```bash
"$AOC_PYTHON" evaluate.py --out "$AOC_LAB_DIR/evaluation/final-summary.json" FIRST_RUN SECOND_RUN
```

The evaluator reads the Wazuh alert store and allows a scheduled monitor cycle after ingestion. The [setup guide](SETUP.md) explains how to view alerts, inspect source records, and run the supervised response check.

## Results

The archived evaluation contains **128 controlled trials**, **192 indexed sensor records**, and **32 Wazuh correlation alerts**. All 32 dual-signal trials produced a correlated alert. The report compares single-sensor alerts, their union, and correlation, and includes latency, controls, response measurements, and academic references. The workload covers IPv4 UDP lab traffic and inert file markers. Live packet timing can affect IDS decisions, so compare new runs with the archived measurements using the evaluator.

## GitHub and report files

Publish only the **`phase2/` folder**. It contains about **1 MB** of scripts, report, evidence, and model files. Setup downloads container and VM images into local storage. [Publishing checklist](PUBLISHING.md)

To regenerate the bundled PDF, run these commands after installing the host packages from the setup guide. The reporting dependencies are pinned in [requirements-report.txt](requirements-report.txt).

```bash
python3.14 -m venv "$AOC_LAB_DIR/report-venv"
"$AOC_LAB_DIR/report-venv/bin/python" -m pip install -r requirements-report.txt
"$AOC_LAB_DIR/report-venv/bin/python" report.py --summary evidence/final-summary.json \
  --calibration evidence/calibration-summary.json \
  --controls evidence/monitor-controls.json \
  --response evidence/response.json \
  --output AOC-IDS_Phase_2_Final_Report.pdf
```
