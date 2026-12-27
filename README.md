# Automated Powertrain Calibration Data Analyzer

A Python and Streamlit tool for **automated post-processing of simulated
powertrain test measurements**. It validates time-series data, calculates
signal statistics, screens for sustained torque tracking deficits and thermal
excursions, visualizes the evidence and generates an offline engineering report.

The project demonstrates a measurement-analysis workflow relevant to HIL/SIL/VIL
calibration and validation engineering. It does not connect to an ECU or
perform calibration, closed-loop simulation, fault diagnosis or vehicle safety
validation. All included measurements and screening criteria are synthetic or
illustrative; they are not Ford or any other OEM specifications.

## Demo

![Running Streamlit application: drive cycle and dataset overview](outputs/screenshots/interface_overview.png)

| Original demonstration dataset | Result |
| --- | --- |
| Recorded samples / signals | 3,000 / 7 |
| Observed time span / estimated sample rate | 299.9 s / 10 Hz |
| Sustained torque deficit | 181.9–190.1 s; peak 36.35% |
| Sustained coolant excursion | 211.7–241.2 s; peak 114.76 °C |
| Data-quality issues | 2 (invalid throttle, missing fuel rate) |

The detector uses actual timestamps, data-validity checks, configurable
thresholds and minimum event duration. Torque screening also requires
sufficient and relatively stable demand. Missing evidence is not treated as
a pass.

[Example HTML report](outputs/reports/powertrain_engineering_report.html) ·
[Engineering plots](outputs/plots/) ·
[Verification evidence](docs/VERIFICATION.md)

## Get started

**Python 3.12 recommended** (tested with 3.12.16). Streamlit 1.69.0 requires
Python 3.11 or later. The four direct dependencies in requirements.txt are
pinned to the versions used in final verification; pip installs their
dependencies automatically.

### Windows PowerShell

Open the project root in VS Code. Create the environment once; if you already
have a working Python 3.12 environment from an earlier stage, skip the first
command.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open the URL shown in the terminal (normally http://localhost:8501). The
synthetic demo loads automatically. Explicitly calling the virtual
environment's interpreter avoids VS Code selecting the system Python 3.10.
If Python 3.12 is unavailable, install it first and verify with
`py -3.12 --version`. If an existing environment uses Python 3.10, create
a fresh Python 3.12 environment in a separate directory instead of trying to
upgrade the old environment in place.

### Linux/macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

### Using the application

1. Select **Synthetic demo** or **Upload CSV** (up to 20 MB).
2. Review the Overview and Data quality views.
3. Use Events to inspect the detected intervals, peak values, rule coverage
   and an event detail plot.
4. Review Signal plots and Statistics. Independent axes preserve units.
5. Change the screening settings in the sidebar to explore sensitivity.
6. Select Report, then **Download HTML report**. The report opens offline
   with embedded plots and can be printed to PDF from a browser.

Event, statistics and data-quality tables can be downloaded as CSV. Uploaded
measurements are analyzed in memory; the app does not write uploaded files to
disk.

![Running Streamlit application: detected events and event investigation](outputs/screenshots/interface_events.png)

## Input CSV

Use a comma-separated header, decimal point and one row per time sample.
Timestamps must be numeric, finite, non-negative, unique and strictly
increasing, and at least two rows are required. Units are encoded in the
headers; conversion and asynchronous logging alignment are outside scope.

| Column | Unit | Required |
| --- | --- | --- |
| time_s | s | Yes |
| engine_rpm | rpm | Yes |
| engine_torque_nm | N·m | Yes |
| vehicle_speed_kph | km/h | Yes |
| throttle_pct | % | Yes |
| coolant_temp_c | °C | Yes |
| fuel_rate_lph | L/h | Yes |
| torque_request_nm | N·m | Optional |

The full schema, data-validity checks and rule mathematics are documented in
[Engineering methods](docs/ENGINEERING_METHODS.md).

## Architecture

```mermaid
flowchart TD
    A[CSV measurements] --> B[data_io.py: parse and validate]
    B --> C[Validated time-series and quality issues]
    K[config.py: screening settings] --> D[analysis.py: statistics and events]
    C --> D
    D --> E[visualization.py: engineering figures]
    C --> E
    D --> F[report.py: HTML report]
    E --> F
    C --> F
    D --> G[app.py: interactive views and downloads]
    C --> G
    E --> G
    F --> G
```

| Component | Responsibility |
| --- | --- |
| src/data_io.py | CSV loading, schema and time-base validation, issue records |
| src/config.py | Shared and validated screening thresholds |
| src/analysis.py | Descriptive statistics, torque eligibility, event grouping and coverage |
| src/visualization.py | Reusable Matplotlib figures with actual timestamps |
| src/report.py | Self-contained HTML, dynamic findings, source checksum and plots |
| app.py | Streamlit controls, views and download actions |
| scripts/ | Standalone stage checks and controlled validation-case generator |
| data/ | Original synthetic demo and two reproducible validation cases |
| tests/ | Unit and integration tests |
| docs/ | Engineering methods, verification evidence and portfolio preparation |
| outputs/ | Example plots, actual application screenshots and sample HTML report |

The diagram shows data dependencies, not a rigid execution order: the
application and standalone scripts orchestrate shared functions. UI, plots
and reports use the same validated data and rule configuration.

## Reproduce the analysis

Run from the project root using the environment's Python executable. On
Linux/macOS, replace the executable prefix with `.venv/bin/python`.

```powershell
.\.venv\Scripts\python.exe -m scripts.check_data
.\.venv\Scripts\python.exe -m scripts.check_statistics
.\.venv\Scripts\python.exe -m scripts.check_anomalies
.\.venv\Scripts\python.exe -m scripts.check_visualization
.\.venv\Scripts\python.exe -m scripts.check_report
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The plot and report scripts regenerate files in outputs/ using the original
3,000-row demo and default criteria. The generated report timestamp will
change; its source-file digest identifies the analyzed bytes.

### Controlled verification cases

The original demo is preserved as a fixed regression fixture. In addition to
it, use a separate, deterministic generator:

```powershell
.\.venv\Scripts\python.exe -m scripts.generate_validation_data
```

Upload either CSV in data/validation/ with default settings:

| Case | Expected operating events | Expected data-quality issues |
| --- | ---: | ---: |
| nominal.csv | 0; both rules evaluated | 0 |
| injected_faults.csv | 2 (torque deficit and thermal excursion) | 2 |

The generator makes prescribed signal profiles with known injected
deviations; it does not recreate the original demo or model vehicle dynamics.
The short thermal excursion in injected_faults.csv is deliberately excluded
by the persistence criterion. See [Verification](docs/VERIFICATION.md) for
exact expected intervals and tests.

## Limitations and engineering interpretation

- Thresholds are configurable examples, not calibrated ECU protections or OEM
  acceptance limits. Detection does not establish an underlying cause.
- Only synchronized CSV data is supported; no CAN/ASAM ingestion, time
  alignment, live HIL/VIL connection or ECU flashing is implemented.
- No physics-based engine/vehicle, actuator, or thermal model is used.
  Prescribed signal relationships are not proof of vehicle performance.
- Data-quality issues are separated from operating events. Missing samples
  are not interpolated and long time gaps break events.
- Rules cover selected operating conditions only; zero detected events is not
  proof of a fault-free system or vehicle safety.
- Fuel rate is a volumetric rate, not distance-normalized fuel economy.
- The local UI recomputes on changes. Performance for long, high-frequency or
  asynchronous captures has not been characterized. The report displays
  at most 200 quality detail rows; the full issue CSV is available via the UI.

## Further reading

- [Engineering methods and design decisions](docs/ENGINEERING_METHODS.md)
- [Verification matrix and evidence](docs/VERIFICATION.md)
- For a personal interview demonstration and publishing checklist, see the
  separate portfolio guide in the project delivery.

## Technology

Python · Pandas · NumPy · Matplotlib · Streamlit · standard-library unittest

Independent learning project. No proprietary OEM measurements, thresholds,
test requirements or calibration files are intended to be included.
