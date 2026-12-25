# Evaluation evidence

- [Final summary](final-summary.json) aggregates both 64-trial runs, compares alert policies, and reports latency.
- The [first run](6d3628034350/) and [second run](3e26246d540c/) contain the run settings, separate trial ground truth, guest UDP capture, indexing acknowledgements, indexer records, and stored Wazuh alerts.
- [Monitor controls](monitor-controls.json) records the positive pair, negative join cases, and duplicate-write check.
- [Response](response.json) records the verified quarantine and release and their Velociraptor flow IDs.
- [Commissioning summary](calibration-summary.json) uses the earlier endpoint batching configuration and is reported separately from the final results.

The captures are small UDP traces generated within the disposable lab. Run IDs and client IDs identify the evaluation records. The live software, machine credentials, VM image, and training datasets are separate. See the [final report](../AOC-IDS_Phase_2_Final_Report.pdf) for methodology and citations.
