# Automated Powertrain Calibration Data Analyzer

Stage 6: CSV ingestion, data quality validation, descriptive statistics, anomaly detection, engineering visualization, interactive Streamlit interface and automated engineering report generation.

This is a simulated measurement-analysis portfolio project; it does not calibrate
an ECU or validate vehicle safety.

## Setup (Windows PowerShell)

Run from the extracted project folder (Python 3.12 used for verification).
Streamlit 1.69.0 requires Python 3.11 or later. If your Stage 5 virtual
environment already works, reuse it rather than creating a new one:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m scripts.check_data
.\.venv\Scripts\python.exe -m scripts.check_statistics
.\.venv\Scripts\python.exe -m scripts.check_anomalies
.\.venv\Scripts\python.exe -m scripts.check_visualization
.\.venv\Scripts\python.exe -m scripts.check_report
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Design

- `src/data_io.py` loads CSV files and returns cleaned numeric measurements and
  traceable data-quality issues.
- Required signals and engineering units are encoded in column names.
- `torque_request_nm` is optional; it enables torque-tracking screening when present.
- Invalid schema or timestamps block processing.
- Missing, nonnumeric, nonfinite and out-of-range measurements are flagged and
  masked as NaN without dropping otherwise useful samples.
- Negative actual or requested torque is allowed. Elevated coolant temperature
  remains a valid measurement and may trigger operational anomaly screening.

The supplied CSV has 3,000 samples and seven measurement signals. Two intentionally
injected quality issues should be reported: throttle at 278.2 s and missing fuel
rate at 283.7 s. The synthetic drive profile is not a closed-loop vehicle model.


## Descriptive statistics

- `src/analysis.py` provides `calculate_statistics(clean)` and
  `summarize_dataset(clean)` independently of the UI.
- Statistics exclude NaN values. The unavailable count includes both missing
  and invalid measurements that were masked during validation.
- Standard deviation describes the recorded valid values (population standard
  deviation, ddof=0). Values are sample-weighted, not time-weighted.
- Elapsed time is the difference between the last and first timestamps. The
  estimated sampling rate is the inverse of the median sampling interval.
- Discrepancies in sampling intervals are visible from their minimum and maximum.
  The anomaly detector uses actual timestamps and breaks events at large sampling gaps.


## Anomaly detection

The screening thresholds in `src/config.py` are **illustrative** and not OEM
calibration requirements or vehicle safety limits.

| Rule | Condition | Minimum observed span |
| --- | --- | --- |
| Elevated coolant temperature | Coolant > 110 degC | 3.0 s |
| Torque tracking deficit | Deficit > 25%; requested torque >= 100 Nm; throttle >= 35%; absolute requested torque rate <= 50 Nm/s | 1.0 s |

Torque deficit (%) = 100 * (requested - actual) / requested, evaluated only under
positive, sufficiently high requested torque. Requested torque rate is calculated
from adjacent valid samples using their real time difference. The first sample
and samples following a large gap cannot establish request stability.

`group_events()` converts consecutive violating samples into observed events.
A nonviolating or unavailable measurement splits a group. A timestamp gap larger
than 2.5 times the median interval also splits a group by default (0.25 s for the
synthetic dataset). Duration = last violating timestamp - first violating
timestamp. The tool does not extrapolate beyond observed samples.

`detect_anomalies(clean, config)` returns an event table and rule evaluation
summary. A missing requested-torque signal, or no eligible operating conditions,
is reported as not evaluated, not as a pass. Zero detected events does not
demonstrate the absence of faults. Data-quality issues remain separate.

Run the default screening script to reproduce the expected events:

| Rule | First / last violating timestamp | Observed span | Peak |
| --- | --- | --- | --- |
| Torque tracking deficit | 181.9 / 190.1 s | 8.2 s | 36.35% |
| Elevated coolant temperature | 211.7 / 241.2 s | 29.5 s | 114.76 degC |

The steady-demand filter and persistence criteria reduce some transient false
positives, but remain deliberately simplified: they do not model ECU protections,
gear shifts, torque arbitration, all load transitions or the expected dynamic
response. The detector also assumes the supplied signals share a time base.
It may miss intermittent excursions or limitations outside the configured
operating window. The relative gap criterion depends on the median interval,
so a severely sparse capture or mixed sampling rates require further review.
These results are simulated screening observations, not confirmed diagnoses.


## Engineering visualization

Install the updated requirements to add Matplotlib. Run
`python -m scripts.check_visualization` from the project root. It generates PNG
figures in `outputs/plots/` from the supplied CSV using the current diagnostic
configuration.

- `overview.png`: synchronized vehicle speed, engine RPM and throttle position.
- `torque_tracking.png`: actual and requested torque in Nm, with a separate
  diagnostic deficit panel in percent and the configured screening threshold.
- `coolant_temperature.png`: measured coolant temperature, configured limit,
  detected event interval and peak measurement.
- `fuel_rate.png`: volumetric fuel rate in L/h with event context.
- `torque_tracking_detail.png`: magnified event view, generated when the detector
  finds a torque tracking event.

The reusable functions in `src/visualization.py` return Matplotlib Figure
objects, without opening windows or writing files. The script handles export;
the same objects can later be displayed in Streamlit or embedded in reports.

Signals with different engineering units use independent, shared-time axes.
Requested and actual torque share one axis because they use the same units.
Purple and orange shading represent detected torque and thermal event intervals,
respectively. Cross markers at the top of signal axes indicate unavailable
samples at those timestamps; their vertical position is not a measurement.
NaN samples and timestamp gaps remain discontinuities, never interpolated.

The shared `calculate_torque_metrics()` function in `src/analysis.py` supplies
both the detector and the torque deficit figure. A blank deficit trace means
the rule's operating conditions were not met or required data was unavailable;
it does not mean zero deficit. A missing requested-torque signal produces an
explicit diagnostic-unavailable message. Event shading and peaks come directly
from the event table. When changing thresholds, rerun detection with the same
configuration before generating figures.

These plots describe simulated measurements. Fuel rate is not distance-normalized
fuel economy, the vehicle speed is prescribed rather than a closed-loop response,
and observed deviations do not establish root cause or real vehicle safety.


## Streamlit application

From the project root, install the updated requirements and launch:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the local URL printed in the terminal (normally http://localhost:8501).
Streamlit 1.69.0 is pinned because the UI and file-upload integration tests
were verified with this version. No separate browser testing package is required
to run either the app or the automated test suite.

The **Synthetic demo** opens automatically. **Upload CSV** accepts the defined
measurement schema (up to 20 MB), with requested torque optional. A malformed
schema or invalid time base blocks analysis and shows an error. Missing or invalid
signal values are reported separately. No uploaded files are written to disk by
the application.

The sidebar exposes the thermal and torque deficit thresholds, minimum
durations, torque-demand filters and gap factor. Changing a setting reruns
validation, analysis and the current view with a single configuration.

| View | Purpose |
| --- | --- |
| Overview | Dataset metadata and synchronized drive-cycle signals |
| Events | Event table, selected-event investigation and rule coverage |
| Signal plots | Torque, temperature, fuel rate or up to four selected signals |
| Statistics | Data availability and numerical signal characterization |
| Data quality | Traceable missing/invalid measurements and cleaned data preview |
| Report | Download a consolidated HTML engineering report for the current analysis |

The Events, Statistics and Data quality views can export their corresponding
machine-readable CSV tables. The Report view exports the consolidated engineering
report, including figures and the current screening criteria.

The screenshots in `outputs/screenshots/` were captured from the running
Streamlit application using the synthetic demo, not generated mockups.
The app is intentionally local and reruns the analysis on changes; large
files may take longer than the small demonstration dataset.

## Automated engineering report

Select **Report** in the Streamlit application and click **Download HTML report**.
The report can be opened offline in a browser or printed to PDF using the
browser's print dialog. No additional Python dependencies are required.

Alternatively, run the standalone example from the project root:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_report
```

The generated sample is saved as
`outputs/reports/powertrain_engineering_report.html`. The application and
standalone script use the same report generator.

- `src/report.py`: `generate_report()` accepts the validated measurements,
  quality issues, current diagnostic configuration, detected events and rule
  coverage. It returns a complete HTML document without writing to disk.
- `build_conclusions()` translates the actual screening results into concise
  findings and suggested engineering follow-up. It distinguishes rules with
  zero detected events from rules with no eligible data.
- `_figure_html()` converts Matplotlib figures into in-memory PNG images using
  `BytesIO` and embeds them as Base64 data in the report. No external image
  files or network connection are required.
- `scripts/check_report.py` reads the synthetic dataset, calculates the analysis
  and writes the example HTML file.
- `app.py` uses the exact analysis and configuration currently displayed
  in Streamlit. The source-file SHA-256 digest identifies the original input
  bytes and the UTC generation timestamp records when the report was produced.

The report includes dataset metadata, statistics, event intervals, peak and mean
values, evaluation coverage, diagnostic thresholds, quality issues, plots,
conclusions and limitations. Quality detail is limited to the first 200 issue
records to keep the document manageable; the total counts are not truncated.
Use the Data quality view to export the complete issue table.

Experiment: change the torque deficit threshold to 40% and the coolant
temperature threshold to 120 degC, then export a new report. The synthetic
demo should report zero detected operating events while still reporting both
data-quality issues. This demonstrates configuration sensitivity, not a vehicle
safety pass or the absence of actual faults.

## Verification

Run all 59 automated tests using the unittest command above. The suite
includes data ingestion, statistics, anomaly detection, visualization,
nine Streamlit AppTest integration tests and seven report tests. Report
tests cover dynamic conclusions, missing signals, configuration changes,
embedded figures, escaping input text, and large issue tables.

The sample report was also opened in a browser without external assets;
the actual Streamlit download was checked for the expected event results,
source checksum and five embedded plots. The Report view screenshot is in
`outputs/screenshots/interface_report.png`.
