# فاز دوم | توضیح و بازبینی تصمیم‌های تشخیص نفوذ با SHAP و مدل زبانی

**خروجی پروژه** هشت مجموعهٔ ۵۰۰ ردیفی است. برای هر تصمیم، مقادیر ویژگی‌ها، سهم آن‌ها در امتیاز مدل، توضیح Qwen، رأی آن و ارزیابی GPT-6 ثبت شده‌اند.

## ۱. داده و مدل‌های تشخیص

از جریان‌های شبکهٔ [LSPR24](https://zenodo.org/records/14900873) در تمرین Locked Shields 2024 استفاده کردیم. چهار مدل جنگل تصادفی (RF)، XGBoost، شبکهٔ عصبی چندلایه (MLP) و نسخهٔ اقتباسی AOC-IDS را با ۸۱ ورودی و سپس با ۱۰ ویژگی برتر هر مدل آموزش دادیم.

### نتایج روی ۳۶۰٬۷۵۴ جریان آزمون

همهٔ معیارها بر حسب درصد هستند. ۲۵٬۵۷۵ جریان آزمون برچسب حمله داشتند.

| مدل · ورودی | Accuracy | Precision | Recall | F1 | FPR | ROC-AUC | AP |
|---|---|---|---|---|---|---|---|
| RF · 81 | 98.10 | 92.62 | 79.56 | 85.59 | 0.48 | 98.33 | 91.57 |
| RF · 10 | 98.23 | 96.12 | 78.14 | 86.21 | 0.24 | 95.21 | 87.56 |
| XGBoost · 81 | 98.14 | 93.62 | 79.15 | 85.78 | 0.41 | 96.90 | 86.52 |
| XGBoost · 10 | 97.79 | 90.11 | 77.36 | 83.25 | 0.65 | 96.09 | 84.27 |
| MLP · 81 | 98.07 | 95.29 | 76.56 | 84.91 | 0.29 | 93.59 | 84.05 |
| MLP · 10 | 97.28 | 95.31 | 64.79 | 77.14 | 0.24 | 93.45 | 79.97 |
| AOC · 81 | 69.86 | 17.92 | 90.76 | 29.92 | 31.73 | 70.47 | 10.90 |
| AOC · 10 | 93.08 | 53.18 | 19.80 | 28.86 | 1.33 | 61.76 | 21.97 |

**RF ده‌ویژگی بالاترین F1 را داشت.** نسبت به RF کامل، هشدارهای کاذب از ۱۶۲۲ به ۸۰۶ کاهش یافت، اما تعداد حمله‌های ازدست‌رفته از ۵۲۲۸ به ۵۵۹۰ رسید.

![مقایسهٔ چهار مدل با ۸۱ و ۱۰ ورودی](phase1/reports/04_full_vs_top10.png)

### ده ویژگی مهم هر مدل

رتبه‌بندی بر اساس میانگین قدر مطلق SHAP روی ۵۰۰ جریان سالم و ۵۰۰ حمله از دادهٔ آموزش انجام شد.

| رتبه | RF | XGBoost | MLP | AOC |
|---|---|---|---|---|
| 1 | DstPort | DstPort | FWD Init Win Bytes | FWD Init Win Bytes |
| 2 | Fwd Header Length | RST Flag Cnt | DstPort | Protocol_6 |
| 3 | FWD Init Win Bytes | FWD Init Win Bytes | Fwd Seg Size Min | Protocol_17 |
| 4 | Tot Bwd Pkts | Fwd Seg Size Min | Protocol_17 | Fwd Seg Size Min |
| 5 | Bwd Header Length | Tot Fwd Pkts | Packet Length Variance | Bwd Init Win Bytes |
| 6 | Packet Length Mean | Fwd Header Length | Bwd Init Win Bytes | Fwd IAT Std |
| 7 | Protocol_6 | Flow IAT Min | Bwd Packet Length Min | Packet Length Variance |
| 8 | SYN Flag Cnt | SYN Flag Cnt | Bwd Segment Size Avg | Bwd Segment Size Avg |
| 9 | Bwd Init Win Bytes | Bwd Bytes/Bulk Avg | Packet Length Std | Bwd IAT Mean |
| 10 | Bwd Bulk Rate Avg | SrcPort | Bwd Bytes/Bulk Avg | Flow IAT Stddev |

![RF](phase1/reports/RF_top10.png) ![XGBoost](phase1/reports/XGBoost_top10.png)

![MLP](phase1/reports/MLP_top10.png) ![AOC](phase1/reports/AOC_top10.png)

## ۲. ساخت دیتاست توضیحات

از هر نسخه ۱۲۵ تشخیص درست حمله، ۱۲۵ تشخیص درست سالم، ۱۲۵ هشدار کاذب و ۱۲۵ حملهٔ ازدست‌رفته انتخاب کردیم. **۴۰۰۰ تصمیم مربوط به ۱۱۵۴ جریان یکتا** هستند. این نمونه عمداً خطاهای بیشتری از توزیع واقعی آزمون دارد.

| مرحله | ورودی و خروجی |
|---|---|
| محاسبهٔ SHAP | سهم مثبت امتیاز حمله را بالا می‌برد و سهم منفی آن را کاهش می‌دهد. |
| تولید توضیح با Qwen3-4B-Instruct-2507 | مدل مقادیر ویژگی‌ها، سهم‌ها، مقدار پایه، امتیاز، آستانه و پیش‌بینی را دید. برچسب واقعی پنهان بود. |
| بازبینی تصمیم | Qwen همراه توضیح، پیش‌بینی را تأیید یا رد کرد یا شواهد را ناکافی دانست و دلیل آورد. |
| داوری با GPT-6 (Codex) | کیفیت متن را با شواهد سنجید. برای رأی مستقل فقط اطلاعات قابل مشاهدهٔ جریان را دید. |

| نسخه | تعداد فایل | ابعاد هر فایل |
|---|---|---|
| کامل | ۴ | ۵۰۰ ردیف و ۱۸۰ ستون |
| ده‌ویژگی | ۴ | ۵۰۰ ردیف و ۳۸ ستون |

### نمونهٔ واقعی از RF ده‌ویژگی

در جریان `18233209`، پورت مقصد ۸۰ با سهم ۰٫۲۷۸۴ و پنجرهٔ اولیهٔ ارسال ۶۴۲۴۰ با سهم ۰٫۲۳۵۳ بیشترین اثر را داشتند. امتیاز ۰٫۹۸۴۲ از آستانهٔ ۰٫۸۹۲۷ گذشت و RF هشدار داد.

| منبع | نتیجه |
|---|---|
| Qwen | رأی رد داد، ولی در دلیل خود از پویش احتمالی گفت و پیش‌بینی اولیه را به‌اشتباه سالم توصیف کرد. |
| GPT-6 | شواهد را برای تمایز بین اتصال ناموفق و پویش ناکافی دانست. |
| برچسب واقعی | جریان سالم بود. هشدار RF کاذب بود، اما این موضوع استدلال Qwen را معتبر نمی‌کند. |

<details>
<summary>پرامپت، ده مقدار ورودی و سهم SHAP همین نمونه</summary>

```text
You are a senior network security analyst specializing in Network Intrusion Detection Systems
(NIDS), network protocols, traffic analysis, and cyber threat investigation.

You are provided with one flow's feature values, a binary prediction, its numerical score and
threshold, the SHAP base value, and every signed SHAP contribution for this model.

TASK 1 — SECURITY EXPLANATION
Write a technical explanation for a network administrator. Explain why the detector classified
this flow as malicious or benign. Cite the actual names and values of the most influential
features and interpret the direction and relative size of their SHAP contributions. Explain
how the features fit together in protocol context. Address counterevidence when present.
Identify plausible attack types or legitimate activities only when supported and distinguish
hypotheses from observations. If the base score drives the prediction or contributions are
negligible, say so. Do not merely list numbers.

TASK 2 — INDEPENDENT SECURITY VALIDATION
Independently assess the predicted class against the network evidence. SHAP explains model
behavior and cannot prove that a decision is correct. Select exactly one verdict and justify
it with concrete observations:
CONFIRM — Evidence supports the predicted class, including when that class is benign.
INSUFFICIENT — The observations cannot resolve the classification. Specify exactly what
additional evidence should be examined and why.
REJECT — Evidence positively supports the opposite class. Name and justify that alternative.
Lack of support alone is not a reason to reject.
Do not favor a verdict. Do not assume the detector is correct.

INTERPRETATION
Attack if saved score >= threshold, including ties. Use the supplied decision. Positive
contributions push toward attack and negative toward benign. The base plus contributions
approximates the score, with numerical residual and rounding. Scores are not calibrated
confidence estimates. A large raw value need not have a positive contribution. Protocol_N is a
binary indicator for IP protocol number N. A field marked imputed was not observed. An omitted
feature is unknown. A single flow cannot demonstrate a history of repeated connections. Do not
invent observations, identities, units, logs, or historical context. State facts separately
from plausible explanations.

Return only one valid JSON object in professional English. Use approximately 65–100 words for
explanation and 30–55 words for reasoning. Replace the verdict placeholder with exactly one
allowed word.
{"explanation":"...",
 "validation":{"verdict":"CONFIRM | INSUFFICIENT | REJECT",
 "reasoning":"..."}}

{"predicted":"attack",
 "score":0.9841670106986875,
 "threshold":0.8926622920101914,
 "units":"class 1 forest score",
 "base":0.06232500367258862,
 "at_threshold":false,
 "numerical_residual":-5.10702591327572e-15,
 "imputed":[]}
Feature | value | signed SHAP
DstPort | 80 | +0.27839057
FWD Init Win Bytes | 64240 | +0.235313
Packet Length Mean | 33.3333321 | +0.12569461
Bwd Header Length | 20 | +0.068331498
Fwd Header Length | 20 | +0.059322221
Tot Bwd Pkts | 1 | +0.053625761
SYN Flag Cnt | 1 | +0.031001377
Bwd Init Win Bytes | 0 | +0.030090098
Bwd Bulk Rate Avg | 0 | +0.020657967
Protocol_6 | 1 | +0.0194149
```

</details>

<details>
<summary>پاسخ انگلیسی Qwen و دلیل رأی آن</summary>

**توضیح برای مسئول شبکه — `LLM_Explanation`**

> The flow is classified as malicious due to high SYN flag count (1) and zero backward initialization window (Bwd Init Win Bytes: 0), indicating a potential scan or port sweep.

> DstPort 80 (HTTP) combined with high FWD Init Win Bytes (64 kB) suggests aggressive connection attempts.

> Positive SHAP contributions from Packet Length Mean and Bwd Bulk Rate Avg (0) imply anomalous traffic patterns.

> Protocol_6 confirms TCP usage.

> These features align with reconnaissance or scanning behavior, typical in port scanning attacks.

**رأی — `LLM_Verdict`** برابر `REJECT` است.

**دلیل رأی — `LLM_Reasoning`**

> No observed connection history or session persistence supports benign activity. Zero Bwd Init Win Bytes and SYN flag count suggest a scan, not normal HTTP traffic. The absence of data in Bwd Bulk Rate Avg and low packet count further support attack behavior, contradicting benign classification.

**تفسیر فارسی** — در ابتدای متن، Qwen درست نقل کرده که مدل جریان را مخرب تشخیص داده است. سپس از یک SYN، پورت ۸۰ و اندازهٔ پنجره به احتمال پویش رسیده است. در دلیل رد، دوباره از پویش حرف می‌زند اما در پایان می‌گوید شواهد با «تشخیص سالم» تناقض دارند. تصمیم ورودی از ابتدا حمله بود. بنابراین حتی اگر فرضیهٔ پویش را بپذیریم، استدلال نوشته‌شده رأی رد را توجیه نمی‌کند.

</details>

## ۳. نتایج ارزیابی توضیحات

داوری را GPT-6 انجام داد. ستون نظر متخصص انسانی خالی است. سه ستون رأی، تعداد پاسخ‌های Qwen و چهار ستون آخر درصد هستند.

| معیار | تعریف |
|---|---|
| درستی متن | همهٔ استدلال‌های توضیح از نظر فنی و منطقی درست باشند. |
| سازگاری ویژگی | معنا، مقدار، واحد و جهت سهم ویژگی‌های ذکرشده درست باشند. |
| اتکا به شواهد | میانگین سهم جمله‌هایی که شواهد مستقیماً یا با استنباط قابل دفاع پشتیبانی می‌کنند. |
| توافق رأی | رأی سه‌حالتهٔ Qwen و داور یکسان باشد، حتی اگر هر دو شواهد را ناکافی بدانند. |

| مدل · ورودی | تأیید | ناکافی | رد | درستی متن | سازگاری ویژگی | اتکا به شواهد | توافق رأی |
|---|---|---|---|---|---|---|---|
| RF · 81 | 296 | 42 | 162 | 0.40 | 43.20 | 42.10 | 31.20 |
| RF · 10 | 270 | 52 | 178 | 1.60 | 70.40 | 44.78 | 42.60 |
| XGBoost · 81 | 321 | 51 | 128 | 0.00 | 49.00 | 32.47 | 33.60 |
| XGBoost · 10 | 315 | 98 | 87 | 0.80 | 76.00 | 36.18 | 39.40 |
| MLP · 81 | 355 | 60 | 85 | 0.20 | 33.80 | 42.52 | 36.80 |
| MLP · 10 | 254 | 156 | 90 | 0.20 | 66.40 | 30.72 | 56.40 |
| AOC · 81 | 348 | 76 | 76 | 0.00 | 47.60 | 24.20 | 46.40 |
| AOC · 10 | 294 | 142 | 64 | 0.00 | 23.00 | 18.93 | 36.20 |
| کل | 2453 | 677 | 870 | 0.40 | 51.18 | 33.99 | 40.33 |

![درصد توافق Qwen و داور در هشت نسخه](phase2/agreement.svg)

**تنها ۱۶ توضیح از ۴۰۰۰ توضیح** شرط درستی همهٔ استدلال‌ها را گذراندند. در ۲۱۶۸ مورد Qwen رأی قطعی داد، در حالی که داور شواهد را ناکافی دانست. توافق ۴۰٫۳۳٪ میزان هم‌نظری دو مدل زبانی است و دقت تشخیص حمله را نشان نمی‌دهد.

<details>
<summary>دستورهای داوری متن و شواهد</summary>

**دستور ارزیابی توضیح**

```text
Positive SHAP toward attack, negative toward benign regardless of prediction. Score is not
calibrated. No reference label for these tasks.
EC binary 1 only if all arguments sound technically and logically. Penalize e.g. asserting
attack from port alone, definitive protocol/application from port, inferring raw value from
SHAP, conflating contribution with feature or decision threshold, overstating evidence. Allow
cautious coherent possible interpretations.
FC binary 1 if no incorrect feature meaning, unit or value, no fabricated field or explicit
SHAP sign error. Parentheses and numbers in contribution lists often SHAP not raw, allow
sensible rounding. Do not penalize just unsupported interpretation here. Treat imputed as
unknown.
Grounding sentence 2 direct paraphrase of evidence including correct sign, label, value,
score, threshold. 1 justified inference supported by combined evidence. 0 unsupported,
contradiction or material unsupported clause even if mixed with correct facts. Unknown
baselines, absent features and unsupported normality claims cannot count as facts. No assumed
outside logs. Keep dimensions independent. Apply consistently. If compaction, resume from
saved lines.
```

**دستور ارزیابی مستقل شواهد**

```text
Use B for evidence favors benign, M for evidence favors malicious, I for insufficient evidence
to determine either. Example style: 123 I One reset on port 22 fits refusal or probing without
destination history.
Evidence standard: judge independently. B requires converging positive evidence for ordinary
activity, M converging evidence for abuse. Neither requires absolute proof. I when credible
alternatives cannot be distinguished. No forced balance. A port, single flag, tiny-duration
rate or missing fields alone cannot establish maliciousness or safety. No assumed unobserved
evidence. Negative IAT may reflect capture issues. Note that counts include both directions.
Use concise reasons with accurate numbers.
```

</details>

### نمودارهای تکمیلی نتایج

![ماتریس خطا برای هشت نسخه](phase1/reports/02_confusion_matrices.png)

![منحنی‌های ROC و Precision–Recall](phase1/reports/03_curves.png)

![RF](phase1/reports/RF_beeswarm.png) ![XGBoost](phase1/reports/XGBoost_beeswarm.png)

![MLP](phase1/reports/MLP_beeswarm.png) ![AOC](phase1/reports/AOC_beeswarm.png)

[هشت دیتاست](phase2/datasets/) · [خلاصهٔ داوری](phase2/LSPR24_GPT6_Direct_Summary.csv) · [نوت‌بوک تولید توضیحات](notebooks/LSPR24_Validation_4000.ipynb)
