# Verification evidence

## Purpose and scope

This is a software verification matrix for a simulated data-analysis project.
The cases have expected behavior at the algorithm or UI level, not OEM design
requirements. Neither passing these tests nor a zero-event result validates
vehicle safety, ECU calibration or a physical HIL/VIL system.

## Reference results: original demonstration dataset

Run `python -m scripts.check_anomalies` with Python from the project environment.
The preserved demo CSV contains 3,000 rows, 7 signals, 0.0–299.9 s at a nominal
10 Hz. All default rules are evaluated.

| Rule | Start (s) | End (s) | Span (s) | Samples | Peak | Threshold |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Torque tracking deficit | 181.9 | 190.1 | 8.2 | 83 | 36.35% | 25% |
| Elevated coolant temperature | 211.7 | 241.2 | 29.5 | 296 | 114.76 °C | 110 °C |

Two signal cells are flagged independently of the events: throttle at 278.2 s
(118%, out of range) and missing fuel rate at 283.7 s. The analyzer preserves
the other measurements at these timestamps. Coverage is 1,083/3,000
for torque screening and 3,000/3,000 for thermal screening.

## Controlled reference cases

Generate the two bundled validation CSVs using
`python -m scripts.generate_validation_data`. The generator writes the two
files under data/validation/ and leaves the original demo unchanged. Unlike
the original demo, these explicitly defined cases have known injected
intervals and no stochastic parameters. Use default diagnostic settings.

| Case | Injected condition | Expected result |
| --- | --- | --- |
| nominal.csv | No injected deviations in 400 samples at 10 Hz | 0 events; 0 quality issues; both rules evaluated |
| injected_faults.csv | Actual torque = 65% of stable request at 10.0–13.0 s | 1 torque event; 35% peak; 3.0 s span; 31 samples |
| injected_faults.csv | Coolant = 115 °C at 20.0–24.0 s | 1 coolant event; 115 °C peak; 4.0 s span; 41 samples |
| injected_faults.csv | Brief 115 °C excursion at 30.0–30.5 s | Filtered by the 3.0 s minimum duration |
| injected_faults.csv | Invalid throttle 125% at 33.0 s, missing fuel rate at 35.0 s | 2 flagged signal cells; no extra operating events |

Automated tests assert both nominal and injected case outcomes and compare
the committed CSVs with the generator output. The case generator does not
model physical causal relationships between channels.

## Requirements-to-test matrix

The code references below name the corresponding automated test modules.
Several modules cover multiple requirements; test counts are listed separately.

| ID | Software requirement | Representative check / expected behavior | Test module |
| --- | --- | --- | --- |
| IO-01 | Accept valid time-aligned CSV | Correct signal columns, optional torque accepted | test_data_io.py |
| IO-02 | Block invalid format or time base | Empty, duplicate header, absent required signal, duplicate/unordered/invalid time rejected | test_data_io.py |
| IO-03 | Retain valid measurements in partially invalid rows | Missing/invalid values masked; original values traceable | test_data_io.py |
| ST-01 | Compute descriptive statistics and availability | Known values, NaN, all-missing and single valid sample | test_statistics.py |
| ST-02 | Describe actual sampling intervals | Both regular and irregular time bases | test_statistics.py |
| AN-01 | Detect only sustained thermal excursions | Short spike excluded; exact threshold and minimum duration boundaries tested | test_anomalies.py |
| AN-02 | Evaluate torque deficit only under eligible demand | Low/negative request, low throttle and unstable demand filtered | test_anomalies.py |
| AN-03 | Preserve event continuity semantics | Missing measurements and large gaps split events; span uses timestamps | test_anomalies.py |
| AN-04 | Report diagnostic coverage, not an assumed pass | Missing optional torque or no valid coolant explicitly not evaluated | test_anomalies.py |
| AN-05 | Use current valid configuration | Custom criteria change results; invalid settings rejected | test_anomalies.py |
| VZ-01 | Visualize evidence using correct units and time alignment | Actual thresholds, event peaks, eligible torque, gaps, unavailable signals, custom axes | test_visualization.py |
| UI-01 | Run interactive data workflow | Demo, valid upload, invalid upload, missing optional signal, alternate plots, tables | test_app.py |
| UI-02 | Recompute from changed settings | Selected event disappears cleanly; higher limits yield zero detected events | test_app.py |
| RP-01 | Produce portable, current analysis report | Real findings, embedded figures, criteria, coverage, zero events, escaped strings, truncation notice | test_report.py |
| RP-02 | Offer report download in the interface | Report view presents download action | test_app.py |
| VT-01 | Verify known nominal and injected cases | Exact event counts, intervals, magnitudes, quality issues and committed CSV reproducibility | test_validation_data.py |

## Automated suite

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

| Module | Tests |
| --- | ---: |
| test_data_io.py | 11 |
| test_statistics.py | 6 |
| test_anomalies.py | 17 |
| test_visualization.py | 9 |
| test_app.py | 9 |
| test_report.py | 7 |
| test_validation_data.py | 3 |
| **Total** | **62** |

The suite uses standard-library unittest and Streamlit's bundled AppTest.
It exercises deterministic inputs and integration paths rather than relying
only on visual inspection. It is not a quantified real-world detection
performance evaluation, stress test or hardware test.

## Manual demonstration checklist

Use the actual Streamlit interface with the default configuration unless the
step says otherwise:

1. Open the original demo. Expect 3,000 samples, two operating events and two
   quality issues. Inspect both event plots and eligibility coverage.
2. Download the default HTML report and open it offline. Confirm the two
   detected events, five plots, quality issues, configuration and source digest.
3. Set coolant limit to 120 °C and torque deficit limit to 40%. Expect zero
   detected events and the same two quality issues, not a safety pass.
4. Restore default limits. Upload nominal.csv; expect 0/0. Upload
   injected_faults.csv; expect 2/2 and the exact intervals above.
5. Optionally copy a CSV without torque_request_nm and upload it. Expect an
   explicit not-evaluated torque status, independent of thermal screening.
6. Optionally upload a file with duplicate timestamps or a missing required
   column. Expect an error and no analysis results.

Stage 5–6 screenshots in outputs/screenshots show the running interface.
The Stage 6 report was opened offline and the actual Streamlit download was
checked in a browser for its findings, input digest and embedded plots.
Final release testing includes the expanded automated suite; rerun locally
after any dependency, implementation or operating-system change.
