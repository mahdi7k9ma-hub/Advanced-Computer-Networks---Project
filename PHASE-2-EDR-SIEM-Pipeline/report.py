"""Render the Phase 2 evaluation report from measured evidence."""
import argparse
from html import escape
import json
from math import sqrt
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

INK = colors.HexColor("#122538")
SLATE = colors.HexColor("#405567")
TEAL = colors.HexColor("#126A6A")
RULE = colors.HexColor("#D4DFE4")
PALE = colors.HexColor("#E8F4F2")
PAPER = colors.HexColor("#F4F7F9")
FONT_ROOT = Path("/usr/share/fonts/truetype/dejavu")
for name, filename in (
    ("Lab", "DejaVuSans.ttf"), ("Lab-Bold", "DejaVuSans-Bold.ttf"), ("Lab-Italic", "DejaVuSans-Oblique.ttf"),
):
    pdfmetrics.registerFont(TTFont(name, str(FONT_ROOT / filename)))
pdfmetrics.registerFontFamily("Lab", normal="Lab", bold="Lab-Bold", italic="Lab-Italic", boldItalic="Lab-Bold")

STYLES = {
    "title": ParagraphStyle("title", fontName="Lab-Bold", fontSize=29, leading=36, spaceAfter=12, textColor=INK),
    "subtitle": ParagraphStyle("subtitle", fontName="Lab", fontSize=12, leading=19, spaceAfter=17, textColor=SLATE),
    "heading": ParagraphStyle("heading", fontName="Lab-Bold", fontSize=20, leading=26, spaceAfter=11, textColor=INK),
    "sub": ParagraphStyle("sub", fontName="Lab-Bold", fontSize=11, leading=15, spaceBefore=8, spaceAfter=5, textColor=TEAL),
    "body": ParagraphStyle("body", fontName="Lab", fontSize=9.7, leading=15, spaceAfter=8, textColor=INK, alignment=TA_LEFT),
    "caption": ParagraphStyle("caption", fontName="Lab", fontSize=8.1, leading=12, spaceAfter=8, textColor=SLATE),
    "cell": ParagraphStyle("cell", fontName="Lab", fontSize=8.2, leading=11.5, textColor=INK),
    "white": ParagraphStyle("white", fontName="Lab-Bold", fontSize=8.1, leading=11, textColor=colors.white),
    "metric": ParagraphStyle("metric", fontName="Lab-Bold", fontSize=19, leading=26, textColor=TEAL),
    "metric_label": ParagraphStyle("metric_label", fontName="Lab", fontSize=8.5, leading=13, textColor=SLATE),
    "ref": ParagraphStyle("ref", fontName="Lab", fontSize=8.9, leading=14, spaceAfter=10, textColor=INK),
}


def text(value, kind="body"):
    return Paragraph(value, STYLES[kind])


def fmt_pct(value):
    return "—" if value is None else f"{100 * value:.1f}%"


def wilson(successes, total):
    proportion = successes / total
    z = 1.96
    denominator = 1 + z * z / total
    center = (proportion + z * z / (2 * total)) / denominator
    half = z * sqrt(proportion * (1 - proportion) / total + z * z / (4 * total * total)) / denominator
    return f"{100 * (center - half):.1f}–{100 * min(1, center + half):.1f}%"


def sec(value):
    return "—" if value is None else f"{value / 1000:.2f} s"


def grid(headers, rows, widths, compact=False):
    padding = 5 if compact else 7
    values = [[text(escape(str(value)), "white") for value in headers]]
    values += [[text(escape(str(value)), "cell") for value in row] for row in rows]
    table = Table(values, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), INK),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PAPER]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.35, RULE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), padding),
        ("BOTTOMPADDING", (0, 0), (-1, -1), padding),
    ]))
    return table


def cards(pairs):
    table = Table(
        [[ [text(value, "metric"), text(label, "metric_label")] for value, label in pairs]],
        colWidths=[165] * len(pairs), hAlign="LEFT",
    )
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), PALE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 11),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))
    return table


def architecture():
    figure = Drawing(495, 160)
    nodes = [
        (2, 95, 137, 52, "Ubuntu endpoint", "UDP + inert file markers"),
        (178, 101, 132, 44, "AOC-IDS", "Live UDP flow decisions"),
        (178, 35, 132, 44, "Velociraptor", "Client file observations"),
        (350, 68, 142, 59, "Wazuh SIEM", "Index and scheduled alert"),
        (350, 2, 142, 42, "Operator response", "Quarantine and restore"),
    ]
    for x, y, w, h, title, caption in nodes:
        figure.add(Rect(x, y, w, h, rx=4, ry=4, fillColor=PALE if x >= 350 else PAPER, strokeColor=RULE))
        figure.add(String(x + 9, y + h - 17, title, fontName="Lab-Bold", fontSize=9, fillColor=INK))
        figure.add(String(x + 9, y + h - 33, caption, fontName="Lab", fontSize=7.1, fillColor=SLATE))

    def arrow(x, y, end_x, end_y):
        figure.add(Line(x, y, end_x, end_y, strokeColor=TEAL, strokeWidth=1.1))
        if end_x != x:
            figure.add(Polygon([end_x, end_y, end_x - 5, end_y + 3, end_x - 5, end_y - 3],
                               fillColor=TEAL, strokeColor=None))
        else:
            figure.add(Polygon([end_x, end_y, end_x - 3, end_y + 5, end_x + 3, end_y + 5],
                               fillColor=TEAL, strokeColor=None))
    arrow(139, 122, 178, 122)
    figure.add(Line(139, 105, 156, 105, strokeColor=TEAL, strokeWidth=1.1))
    figure.add(Line(156, 105, 156, 57, strokeColor=TEAL, strokeWidth=1.1))
    arrow(156, 57, 178, 57)
    arrow(310, 123, 350, 123)
    figure.add(Line(310, 57, 332, 57, strokeColor=TEAL, strokeWidth=1.1))
    figure.add(Line(332, 57, 332, 78, strokeColor=TEAL, strokeWidth=1.1))
    arrow(332, 78, 350, 78)
    arrow(421, 68, 421, 44)
    return figure


def make_chart(summary, destination):
    labels = ["Routine", "Network only", "Endpoint only", "Dual"]
    values = list(summary["cases"].values())
    fig, axis = plt.subplots(figsize=(7.1, 2.65), dpi=180)
    series = (
        ("network_alerts", "AOC-IDS", "#417296", -0.23),
        ("endpoint_alerts", "Velociraptor", "#1a827d", 0),
        ("correlated_alerts", "Wazuh correlation", "#de8764", 0.23),
    )
    for field, name, color, shift in series:
        axis.bar([i + shift for i in range(len(values))], [r[field] for r in values],
                 width=0.21, color=color, label=name)
    axis.set_xticks(range(len(labels)), labels)
    axis.set_ylabel("Trial-level alerts")
    axis.set_ylim(0, max(case["trials"] for case in values) * 1.15)
    axis.grid(axis="y", alpha=0.2)
    axis.set_axisbelow(True)
    axis.spines[["top", "right"]].set_visible(False)
    axis.legend(loc="upper center", bbox_to_anchor=(0.5, 1.16), frameon=False, ncol=3, fontsize=8)
    fig.tight_layout(pad=0.5)
    fig.savefig(destination, dpi=180, facecolor="white")
    plt.close(fig)


REFERENCES = [
    ("1", "Zhang, X., Zhao, R., Jiang, Z., Sun, Z., Ding, Y., Ngai, E. C. H., and Yang, S.-H. (2024). "
     "AOC-IDS: Autonomous Online Framework with Contrastive Learning for Intrusion Detection. "
     "IEEE INFOCOM, 581–590.", "https://doi.org/10.1109/INFOCOM52122.2024.10621346", "IEEE paper"),
    ("2", "Uetz, R., Hemminghaus, C., Hackländer, L., Schlipper, P., and Henze, M. (2021). "
     "Reproducible and Adaptable Log Data Generation for Sound Cybersecurity Experiments. ACSAC, 690–705.",
     "https://doi.org/10.1145/3485832.3488020", "ACM paper"),
    ("3", "Valeur, F., Vigna, G., Kruegel, C., and Kemmerer, R. A. (2004). "
     "A Comprehensive Approach to Intrusion Detection Alert Correlation. IEEE TDSC, 1(3), 146–169.",
     "https://doi.org/10.1109/TDSC.2004.21", "IEEE paper"),
    ("4", "Sommer, R., and Paxson, V. (2010). Outside the Closed World: On Using Machine Learning for "
     "Network Intrusion Detection. IEEE Symposium on Security and Privacy, 305–316.",
     "https://doi.org/10.1109/SP.2010.25", "IEEE paper"),
    ("5", "Axelsson, S. (2000). The Base-Rate Fallacy and the Difficulty of Intrusion Detection. "
     "ACM Transactions on Information and System Security, 3(3), 186–205.",
     "https://doi.org/10.1145/357830.357849", "ACM paper"),
    ("6", "Wazuh. Create a Security Analytics Detection Workflow. See the guidance on correlating findings across events.",
     "https://documentation.wazuh.com/current/user-manual/data-analysis/detection-workflow.html", "Wazuh documentation"),
    ("7", "OpenSearch. Alerting API. Bucket-level monitors and alert retrieval.",
     "https://docs.opensearch.org/latest/observing-your-data/alerting/api/", "OpenSearch documentation"),
    ("8", "Velociraptor. Client Monitoring. Event artifacts and endpoint result delivery.",
     "https://docs.velociraptor.app/docs/clients/monitoring/", "Velociraptor documentation"),
    ("9", "Velociraptor. Linux.Remediation.Quarantine. Endpoint quarantine and policy removal.",
     "https://docs.velociraptor.app/artifact_references/pages/linux.remediation.quarantine/", "Artifact reference"),
    ("10", "Velociraptor. Limiting Resource Usage. Event batching controls and result delivery.",
     "https://docs.velociraptor.app/docs/artifacts/resources/", "Velociraptor documentation"),
]


def callback(canvas, doc):
    w, h = A4
    canvas.setStrokeColor(RULE)
    canvas.line(50, h - 37, w - 50, h - 37)
    canvas.line(50, 37, w - 50, 37)
    canvas.setFillColor(SLATE)
    canvas.setFont("Lab", 8)
    canvas.drawString(50, h - 29, "ADVANCED COMPUTER NETWORKS  /  PHASE 2")
    canvas.drawString(50, 25, "AOC-IDS, Velociraptor and Wazuh")
    canvas.drawRightString(w - 50, 25, str(doc.page))


def matrix_rows(mapping):
    label = {"ids": "IDS only", "edr": "EDR only", "union": "Either sensor", "correlated": "Correlated"}
    return [[label[name], stats["tp"], stats["fp"], stats["fn"], stats["tn"],
             fmt_pct(stats["precision"]), fmt_pct(stats["recall"]), fmt_pct(stats["f1"])]
            for name, stats in mapping.items()]


def render(summary, controls, response, calibration, out, chart):
    doc = SimpleDocTemplate(
        str(out), pagesize=A4, rightMargin=50, leftMargin=50, topMargin=53, bottomMargin=49,
        title="AOC-IDS, Velociraptor and Wazuh — Phase 2 Evaluation",
        subject="Controlled network and endpoint detection, correlation and response",
    )
    traffic = summary["network_sensor"]
    endpoint = summary["endpoint_sensor"]
    corr_any = summary["any_anomaly"]["correlated"]
    corr_dual = summary["dual_anomaly"]["correlated"]
    union_any = summary["any_anomaly"]["union"]
    case = summary["cases"]
    lat = summary["latency"]
    total_docs = sum(run["monitor"]["documents"] for run in summary["runs"])
    difference = 1 - summary["correlated_alerts"] / summary["sensor_alerts"] if summary["sensor_alerts"] else 0
    run_count = len(summary["runs"])
    control_id = controls["scheduled_alerts"][0]["id"]
    have_response = response.get("table_removed", False) and "restored_ms" in response and "blocked_ms" in response
    make_chart(summary, chart)
    content = [
        Spacer(1, 23),
        text("AOC-IDS, Velociraptor<br/>and Wazuh", "title"),
        text("Implementation and evaluation of a network and endpoint security pipeline<br/>25 December 2026 · Ubuntu lab", "subtitle"),
        cards([(str(summary["trials"]), "live UDP trials"), (str(total_docs), "indexed sensor records"),
               (str(summary["correlated_alerts"]), "native correlated alerts")]),
        Spacer(1, 16),
        text("Abstract", "sub"),
        text(f"The Phase 1 AOC-IDS checkpoint [1] scored flows captured on an Ubuntu endpoint while "
             f"Velociraptor independently monitored the endpoint for inert marker creation. "
             f"Wazuh’s indexer stored both streams and produced persistent alerts when detections shared an endpoint, "
             f"trial and source port within five seconds. Across {run_count} seeded runs, "
             f"the network sensor detected {traffic['tp']} of {traffic['tp'] + traffic['fn']} configured network deviations. "
             f"The endpoint monitor detected {endpoint['tp']} of {endpoint['tp'] + endpoint['fn']} configured file events. "
             f"Correlation recalled {fmt_pct(corr_dual['recall'])} of dual-signal trials and "
             f"{fmt_pct(corr_any['recall'])} of all scenario-positive trials. "
             f"That difference quantifies the coverage lost when corroboration is required."),
        text("Scope", "sub"),
        text("The experiment measures transport, detection, correlation, and reversible response in an owned lab. "
             "All workloads use ordinary UDP and harmless files. The network evaluator uses the frozen UNSW model with "
             "the approximate Phase 1 UDP feature extractor. The experiment leaves general attack coverage "
             "and production false-alert rates unmeasured."),
        Spacer(1, 5),
        architecture(),
        text("Figure 1. Live guest traffic and client monitoring feed the same SIEM. Response is operator-triggered.", "caption"),

        PageBreak(),
        text("1. System design", "heading"),
        text("The testbed used one Intel Core i5-4310U laptop with four logical CPUs and about 15 GiB RAM. "
             "The host ran Ubuntu 26.04, Python 3.14 and CPU PyTorch 2.14.1, Wazuh 5.0.0, and Velociraptor 0.77.6. "
             "A QEMU/KVM guest ran Ubuntu 24.04 with two virtual CPUs, 2 GiB RAM, and user-mode NAT. "
             "Both clocks reported synchronized status."),
        grid(["Component", "Input and decision", "Evidence sent onward"], [
            ("AOC-IDS", "Live Ethernet capture from ens3 in the guest, filtered to IPv4 UDP lab traffic on port 9000. "
             "A flow closes after 250 ms of inactivity.", "One positive or negative decision per observed bidirectional flow. "
             "Records include packet count, IPs, source port, first-packet time and the score time at ingestion."),
            ("Velociraptor", "A client event artifact compares directory listings every second and emits changes "
             "for newly observed .flag files.", "File name, file modification time and observation time from the enrolled "
             "client. A polling adapter forwards each relevant result once."),
            ("Wazuh SIEM", "Both adapters write to the Wazuh-managed OpenSearch index through loopback HTTPS "
             "with a restricted service account. A native bucket monitor runs once per minute [6, 7].",
             "Persistent alerts store the matching bucket and both detection counts. Dashboard alerts can be tied to the source records."),
            ("Response", "An operator uses the Velociraptor API to apply a scoped Linux quarantine to the disposable "
             "endpoint and then remove it [9].", "Flow IDs, command results, blocked and restored connectivity, and a final policy check."),
        ], [100, 203, 192]),
        Spacer(1, 10),
        text("Correlation contract", "sub"),
        text("The join key is <b>run ID + Velociraptor client ID + UDP source port</b>. "
             "The runner assigns a stable asset ID to the capture interface. The artifact reads the port from the "
             "marker filename. This explicit lab convention makes trial pairing reproducible. In a deployment, "
             "equivalent attribution would need trustworthy host-to-network identity and flow telemetry."),
        text("For each key, the monitor requires an AOC anomaly and a Velociraptor detection and checks that their "
             "event timestamps are at most five seconds apart. A 15-minute ingestion lookback accommodates collector "
             "delays. Stable document IDs make duplicate submissions idempotent."),
        text("The Wazuh manager and agent remained active for standard Wazuh monitoring. "
             "The project’s custom events used the Wazuh indexer API with their own mapping and monitor, "
             "so they appear in Alerting and the custom data index."),

        PageBreak(),
        text("2. Experimental method", "heading"),
        text("Uetz et al. [2] motivate the seeded workload, independent experiment logs, and controlled variation. "
             "The comparison of single-sensor alerts, their union, and fused alerts follows the component-wise evaluation "
             "of Valeur et al. [3]. The seed controls scenario order and packet parameters. No online updates, threshold "
             "tuning on the measured trials, or label-based routing were used."),
        grid(["Trial class", "Guest UDP behavior", "Endpoint action", "Ground truth"], [
            ("Routine", "Two request/reply exchanges, TTL 31.", "None.", "Neither signal"),
            ("Network only", "Two to five short unanswered datagrams, TTL 254.", "None.", "Network deviation"),
            ("Endpoint only", "Two request/reply exchanges, TTL 31.", "Create an inert marker.", "Endpoint event"),
            ("Dual signal", "Two to five short unanswered datagrams, TTL 254.", "Create an inert marker.", "Both signals"),
        ], [87, 181, 113, 114]),
        Spacer(1, 9),
        text("Prediction and ground truth", "sub"),
        text("The workload records the intended condition and UDP outcomes in a separate trial manifest. "
             "The classifier consumes captured packet statistics. The scorer loads the completed seed-5009 checkpoint, "
             "fits its decision distributions once from saved training state and fits the feature scaler on the "
             "packaged UNSW training CSV. A rolling 100-flow history feeds the Phase 1 context features. "
             "Unavailable UNSW fields are filled with zeros. Each trial uses a unique source port within its run."),
        text("Comparisons and units", "sub"),
        text("The unit for classification is one trial. Sensor-level scores use the corresponding network or endpoint "
             "condition as ground truth. The pipeline is scored twice: <b>any anomaly</b> counts every condition except "
             "routine as positive, while <b>dual anomaly</b> counts only trials with both conditions. "
             "Precision is TP/(TP+FP), recall is TP/(TP+FN), and F1 is their harmonic mean. "
             "Latency percentiles use linear interpolation and include recorded positive or negative decisions where specified."),
        text("Baseline and controls", "sub"),
        text("Phase 1 reported UNSW accuracy of 89.41% and F1 of 90.28% on the prepared official test CSV. "
             "Its low-prevalence synthetic PCAP attained 94.38% accuracy with only 18/120 anomaly detections "
             "(15% recall). The retained classifier reproduced that PCAP confusion matrix after the feature extractor was "
             "shared with the live sensor. The datasets, scaler fit and workload conditions differ from the live trials. "
             "Accuracy alone can conceal misses at low base rates [5]."),
        text(f"Native monitor controls used six distinct fixture documents from seven writes. The monitor produced one matching "
             f"alert, rejected a pair outside the five-second window, and rejected signals on different flow keys. "
             f"Persisted control alert ID: {escape(control_id)}."),

        PageBreak(),
        text("3. Detection and correlation results", "heading"),
        grid(["Trial class", "Trials", "IDS alerts", "EDR alerts", "Correlated"], [
            (name.replace("_", " ").capitalize(), data["trials"], data["network_alerts"],
             data["endpoint_alerts"], data["correlated_alerts"]) for name, data in case.items()
        ], [137, 71, 92, 93, 102], compact=True),
        Spacer(1, 3),
        Image(str(chart), width=437, height=163, hAlign="CENTER"),
        text("Figure 2. Sensor decisions and native Wazuh alerts for the same trials.", "caption"),
        text("Any-anomaly target", "sub"),
        grid(["Policy", "TP", "FP", "FN", "TN", "Precision", "Recall", "F1"], matrix_rows(summary["any_anomaly"]),
             [116, 35, 35, 35, 35, 81, 79, 79], compact=True),
        Spacer(1, 8),
        text("Dual-anomaly target", "sub"),
        grid(["Policy", "TP", "FP", "FN", "TN", "Precision", "Recall", "F1"], matrix_rows(summary["dual_anomaly"]),
             [116, 35, 35, 35, 35, 81, 79, 79], compact=True),
        Spacer(1, 9),
        text(f"The union recalled {fmt_pct(union_any['recall'])} of scenario-positive trials. "
             f"The correlated queue contained {summary['correlated_alerts']} alerts versus {summary['sensor_alerts']} raw "
             f"sensor alerts, a {fmt_pct(difference)} reduction. That reduction includes suppressing single-sensor "
             f"conditions. The correlated queue is suitable for corroboration priority; the union retains wider coverage."),

        PageBreak(),
        text("4. Delivery and endpoint response", "heading"),
        grid(["Stage", "n", "Median", "95th percentile", "Maximum"], [
            (label, lat[field]["n"], sec(lat[field]["median_ms"]), sec(lat[field]["p95_ms"]), sec(lat[field]["max_ms"]))
            for label, field in (
                ("First flow packet → IDS document", "network_ingest_delay_ms"),
                ("Marker mtime → EDR document", "endpoint_ingest_delay_ms"),
                ("Trial start → native Wazuh alert", "alert_delay_ms"),
            )
        ], [205, 48, 73, 91, 78]),
        Spacer(1, 10),
        text("Delivery timing", "sub"),
        text("Sensor timing ends immediately before dispatch to the local indexer; a separate acknowledgement timestamp "
             "was retained. Correlation timing uses the actual scheduled alert’s creation time. The IDS interval includes "
             "the idle-flow threshold, feature extraction and inference. The EDR interval includes polling, "
             "client buffering, forwarding and the adapter poll. SIEM alerts also wait for the one-minute schedule."),
        text("Batching configuration comparison", "sub"),
        text(f"The commissioning run used a separate seed and different endpoint monitor batching. Its "
             f"endpoint median was {sec(calibration['latency']['endpoint_ingest_delay_ms']['median_ms'])} "
             f"and scheduled alert median was {sec(calibration['latency']['alert_delay_ms']['median_ms'])}. "
             f"The measured runs used a configured three-second transfer wait and 100-row maximum [10]. "
             f"The observed endpoint median was {sec(lat['endpoint_ingest_delay_ms']['median_ms'])}. "
             f"This was a before/after commissioning comparison. Seed and schedule alignment also varied."),
        text("Reversible response", "sub"),
    ]
    if have_response:
        content += [
            text(f"A live alert, <b>{escape(response['alert_id'])}</b>, was selected by the operator. "
                 "The guest reached the private HTTP probe before the test. Velociraptor applied a dedicated nftables "
                 "table. A fresh SSH probe then timed out while the artifact verified its connection to the Velociraptor "
                 "server. The release flow removed the table, and SSH and the HTTP probe succeeded again. A guest-local timed rollback "
                 "served as a safety net."),
            grid(["Observation", "Measured result"], [
                ("Quarantine request → first failed SSH probe",
                 sec(response["blocked_ms"] - response["requested_ms"])),
                ("Release request → first successful SSH probe",
                 sec(response["restored_ms"] - response["release_requested_ms"])),
                ("Velociraptor quarantine flow", response["isolate_flow"]),
                ("Velociraptor release flow", response["release_flow"]),
                ("Dedicated table after release", "Absent"),
            ], [280, 215]),
            Spacer(1, 7),
            text("The timings include probe cadence and connection timeout. An initial run reached the release step "
                 "after a probe timeout. The timed rerun explicitly handles that timeout as a failed probe. "
                 "These are single-run observations.", "caption"),
        ]
    else:
        content.append(text("The response evidence did not verify both isolation and restoration. This report does not count containment as passed."))
    content.extend([
        PageBreak(),
        text("5. Interpretation and reproducibility", "heading"),
        text("Findings", "sub"),
        text(f"The live runs indexed {summary['network_flows_indexed']}/{summary['trials']} expected network flows. "
             f"The endpoint test yielded {endpoint['tp']} true positives and {endpoint['fp']} false positives "
             f"for the exact file-marker rule. That measures collection and transport for a deterministic signal. "
             f"The network detector’s live precision of {fmt_pct(traffic['precision'])} reflects a narrow, seeded workload. "
             f"Compared with the Phase 1 PCAP’s broader variation and lower anomaly prevalence, this lab tests different "
             f"traffic conditions. Sommer and Paxson [4] explain why closed-lab performance does not establish operational generalization."),
        text("Threats to validity", "sub"),
        text("The workload uses one guest, one UDP destination, short repeated patterns and benign artifacts. "
             "NAT and explicit port pairing simplify identity resolution. Cases are balanced for comparison, unlike many operational "
             f"networks. The {corr_dual['tp']}/{corr_dual['tp'] + corr_dual['fn']} dual-signal recall result has a "
             f"descriptive 95% Wilson interval of {wilson(corr_dual['tp'], corr_dual['tp'] + corr_dual['fn'])} under an "
             "independence assumption. Trials within a run share hardware, recent-flow state and scheduler conditions. "
             "The sensor has a "
             "frozen checkpoint and approximate features and covers the configured IPv4 UDP lab traffic. "
             "The scheduled monitor is a policy choice that can suppress useful early single-sensor indicators."),
        text("Recreate the experiment", "sub"),
        text("Use the Phase 1 CPU environment and the local Phase 2 host configuration. Run <b>provision.py</b> to "
             "install the event index, writer, monitor, and client artifact. Run <b>controls.py</b> to check "
             "the correlation contract. Run <b>run_lab.py</b> with the seeds and first ports below, then "
             "<b>evaluate.py</b> to retrieve native SIEM evidence and regenerate the metrics. The optional "
             "<b>test_response.py</b> takes a real alert ID and operates only on the configured test endpoint."),
        grid(["Run ID", "Seed", "First port", "Trials", "Indexed docs", "Native alerts"], [
            (run["metadata"]["run_id"], run["metadata"]["seed"], run["metadata"]["first_port"],
             len(run["trials"]), run["monitor"]["documents"], run["monitor"]["observed_native_alerts"])
            for run in summary["runs"]
        ], [118, 83, 73, 63, 79, 79]),
        Spacer(1, 10),
        text("The evidence bundle includes per-trial ground truth, guest PCAPs, indexed events, scheduled SIEM alert records, "
             "the monitor controls, and the response transcript. The source includes the artifact and monitor definition. "
             "Credentials stay outside the repository."),
        text("Conclusion", "sub"),
        text(f"The deployed system carried both network and endpoint evidence into Wazuh and emitted "
             f"{summary['correlated_alerts']} scheduled correlated alerts. Correlation prioritized corroborated "
             f"episodes, while preserving the original per-sensor records for wider investigation. "
             f"The trial design establishes the behavior of this integration under its defined conditions."),
        PageBreak(),
        text("References", "heading"),
        text("Peer-reviewed literature", "sub"),
    ])
    for number, citation, url, label in REFERENCES:
        if number == "6":
            content.append(text("Implementation documentation", "sub"))
        content.append(text(f"<b>[{number}]</b> {escape(citation)} "
                            f'<link href="{url}" color="#126A6A">{escape(label)}</link>', "ref"))
    doc.build(content, onFirstPage=callback, onLaterPages=callback)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--controls", type=Path, required=True)
    parser.add_argument("--response", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    render(
        json.loads(args.summary.read_text()), json.loads(args.controls.read_text()),
        json.loads(args.response.read_text()), json.loads(args.calibration.read_text()),
        args.output, args.output.with_name("phase2-trial-alerts.png"),
    )
