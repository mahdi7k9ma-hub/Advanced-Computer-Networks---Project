# AOC-IDS with Permutation SHAP

This project reproduced AOC-IDS on **NSL-KDD** and **UNSW-NB15**, added feature explanations using Permutation SHAP, and evaluated retraining with the top 15 and top 10 features. Each dataset was trained and evaluated separately.

Base paper: *AOC-IDS: Autonomous Online Framework with Contrastive Learning for Intrusion Detection*, IEEE INFOCOM 2024. [DOI](https://doi.org/10.1109/INFOCOM52122.2024.10621346) · [Authors' code](https://github.com/xinchen930/AOC-IDS)

## Completed experiments

| Notebook | Work completed |
| --- | --- |
| `01_Train_NSL_KDD.ipynb` | Trained the full-feature model on NSL-KDD. |
| `02_Train_UNSW_NB15.ipynb` | Trained the full-feature model on UNSW-NB15. |
| `03_Local_SHAP_4_Samples.ipynb` | Explained four records predicted as attacks per dataset and plotted feature contributions by absolute SHAP value. |
| `04_Global_SHAP_1000.ipynb` | Calculated SHAP values for 1,000 training records per dataset and ranked features by mean absolute SHAP value. |
| `05_Retrain_Top15.ipynb` | Retrained both models with the top 15 features and the original network sizing rule. |
| `06_Retrain_Top10.ipynb` | Repeated retraining with the top 10 features. |
| `07_Retrain_Fixed_Hidden_15_10.ipynb` | Retrained the 15- and 10-feature models while retaining the full-feature model's hidden-layer sizes. |
| `08_Final_Comparison_Evaluation.ipynb` | Compared five configurations per dataset: full features, 15/10 features with smaller networks, and 15/10 features with fixed hidden-layer sizes. |

The reusable function, `explain_sample`, was implemented in [`xai/permutation_shap.py`](xai/permutation_shap.py). It estimated signed contributions using random feature orders and their reverses. For AOC-IDS, it explained a continuous attack-versus-normal density score rather than a binary label. Encoded columns were treated as individual features.

## Evaluation and results

Accuracy, Precision, Recall, F1, and False Positive Rate were evaluated on the full test sets. Parameter counts, prediction time, and SHAP computation time were also compared. Each configuration was trained once with seed 5009. SHAP timing used 20 shared test records per dataset on a Tesla T4.

- All reduced-feature configurations had lower Accuracy and F1 than the full-feature models in these runs.
- The smaller networks used approximately **98.29–99.83% fewer parameters**.
- The largest measured SHAP speedups were **29.15× for NSL-KDD** and **43.90× for UNSW-NB15**, both with 10 features and fixed hidden-layer sizes.

## Files

- [`executedNotebooks/`](executedNotebooks/): notebooks with saved execution outputs.
- [`outputs/`](outputs/): ZIP archives containing model artifacts, SHAP results, and evaluation outputs.
- [`xai/`](xai/): reusable Permutation SHAP function.
- [`AOC_IDS_Report_FA.docx`](AOC_IDS_Report_FA.docx): Persian report with formulas, figures, and comparison tables.
