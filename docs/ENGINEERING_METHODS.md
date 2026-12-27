# Engineering methods and design decisions

## Scope

The analyzer is a post-processing prototype for simulated, synchronized
powertrain logs. It addresses the analysis and documentation portion of a
test workflow: import → evidence quality → statistical characterization →
operating-condition screening → investigation → report. It is not a
closed-loop plant, ECU calibration utility, test-rig controller or a
replacement for a validated OEM test specification.

## 1. Measurement model

The original demo has 3,000 rows, every 0.1 s, from 0.0 to 299.9 s. The
timestamp is separate from the seven measurement channels.

| Signal | Engineering use | Data validity boundaries |
| --- | --- | --- |
| engine_rpm (rpm) | Engine operating speed | Non-negative |
| engine_torque_nm (N·m) | Actual delivered torque signal | Numeric, finite; negative allowed |
| vehicle_speed_kph (km/h) | Drive-cycle context, speed magnitude | Non-negative |
| throttle_pct (%) | Driver/load context and torque screening condition | 0–100 inclusive |
| coolant_temp_c (°C) | Thermal excursion screening | Numeric, finite |
| fuel_rate_lph (L/h) | Volumetric fuel consumption rate | Non-negative |
| torque_request_nm (N·m, optional) | Reference demand for torque tracking | Numeric, finite; negative allowed |
| time_s (s) | Ordering, timing, duration and sampling statistics | Finite, numeric, non-negative, unique, increasing |

Validity checks are deliberately different from operational screening thresholds.
A coolant measurement above 110 °C should remain available as abnormal operating
evidence, not be deleted as invalid data. Numeric torque may be negative under
overrun or braking; the positive-demand restriction applies only to the
specific torque deficit rule.

Invalid column schema, duplicate headers, invalid time base or fewer than two
samples block processing. Missing and nonnumeric, nonfinite or out-of-range
signal cells become NaN; other valid signals in the row are retained. Issue
records contain zero-based sample index, timestamp, signal, issue type and raw
value. Unknown extra columns are not analyzed. The source input is not modified.

## 2. Descriptive statistics and time base

For each signal, calculate the minimum, maximum, mean, population standard
deviation (ddof=0), valid/unavailable sample counts and availability:

```text
availability (%) = 100 × valid samples / total samples
observed duration = last timestamp − first timestamp
estimated sample rate (Hz) = 1 / median adjacent time interval (s)
```

The median estimate is robust to occasional gaps but does not guarantee
uniform sampling. The analyzer reports minimum and maximum interval to provide
additional context. Statistics exclude NaN; all-unavailable signals retain
unavailable counts rather than fabricated minima, means or zero values.
Means and standard deviations are sample-weighted, not time-weighted.

## 3. Rule-based anomaly screening

Defaults below are illustrative, not engineering release requirements.

| Criterion | Default |
| --- | ---: |
| Coolant temperature threshold | > 110 °C |
| Minimum coolant event observed span | 3.0 s |
| Torque deficit threshold | > 25% |
| Minimum positive requested torque | 100 N·m |
| Minimum throttle | 35% |
| Maximum absolute request change rate | 50 N·m/s |
| Minimum torque event observed span | 1.0 s |
| Maximum continuous gap factor | 2.5 × median sample interval |

### Thermal screening

A candidate is a valid coolant temperature above the configured limit.
Consecutive candidate samples form an event only if the observed duration
meets the minimum. This filters brief spikes, but can also miss real
short-duration excursions. A detected excursion is not proof of cooling-system
failure; confirming a cause would require additional signals and test context.

### Torque tracking screening

```text
deficit (%) = 100 × (requested torque − actual torque) / requested torque
absolute request rate = |request[i] − request[i−1]| / (time[i] − time[i−1])
```

The deficit rule is evaluated only when requested torque is positive and at
least 100 N·m, actual torque and throttle are available, throttle is at least
35%, and the adjacent request change rate is at most 50 N·m/s without a large
time gap. These guards avoid ill-conditioned division at near-zero demand and
reduce some false positives during abrupt demand changes. The first sample and
a missing previous request cannot establish request stability. The actual
condition is deficit strictly greater than the limit (not absolute torque
error, and not a test of excessive delivered torque).

For example, 200 N·m requested and 130 N·m actual implies a 35% deficit. At
stable eligible demand, that value exceeds the default 25% threshold. A single
sample is insufficient for a default sustained event.

The steady demand filter does not model requested-to-actual dynamic response,
gear shifts, torque arbitration, intentional derate, protection strategies,
pedal interpretation or operating-dependent tolerances. A detected deficit
is a symptom. Without additional signals or expected-behavior specifications,
one cannot conclude that the ECU malfunctioned or that calibration is wrong.

### Grouping and coverage

The detector groups consecutive violating samples using their actual
timestamps. A nonviolating or unavailable sample or a time gap larger than
the maximum continuous gap splits a group. At 10 Hz the default maximum gap
is approximately 0.25 s.

```text
event observed span = last violating timestamp − first violating timestamp
```

Eleven consecutive samples at 10 Hz span 1.0 s; the algorithm does not assume
unobserved persistence after the final sample. Events store interval, number
of samples, peak and its timestamp, mean, threshold and unit.

Coverage reports the number of eligible samples and total sample count. An
evaluated rule with zero events is different from a rule not evaluated because
a required signal or operating condition is absent. The original fixture has
3,000 eligible thermal samples and 1,083 eligible torque samples (36.1%).

## 4. Visualization and interpretation

The functions in src/visualization.py return Matplotlib Figure objects without
opening windows or writing files. The standalone script handles file export;
the UI and report use the same figures.

- Drive cycle: speed, RPM and throttle use independent axes and a common time axis.
- Torque: actual and requested torque share N·m axes; the deficit panel is in %.
  The same calculate_torque_metrics function supplies the detector and plot.
- Thermal: measured coolant temperature, limit, detected interval and peak.
- Fuel rate: L/h and event context; not mpg or L/100 km.
- Detail: the longest detected torque event with surrounding recorded context.

Purple/orange event shading comes from the actual event table. Cross markers
identify unavailable samples without implying a measurement magnitude. NaNs
and large gaps are not interpolated. A blank torque deficit trace can mean
ineligible or unavailable data rather than zero deficit.

![Detail of the detected torque deficit](../outputs/plots/torque_tracking_detail.png)

## 5. Reporting and traceability

generate_report accepts the validated data, quality records, settings, events
and evaluation status from a single analysis. The caller must supply a matching
dataset and configuration. It does not rerun anomaly detection with different
settings.

The report includes source filename and type, SHA-256 digest of input CSV bytes,
UTC generation timestamp, time-base metadata, statistics, findings, applied
criteria, coverage, quality evidence, conclusions and embedded figures.
Matplotlib renders PNG into BytesIO; Base64 embedding makes the document
portable and offline. HTML escaping protects the document structure when raw
CSV strings contain markup.

Quality detail is limited to the first 200 issue records with explicit
truncation notice; counts remain complete. The UI supports a full issue CSV.
SHA-256 identifies the source bytes, not the validity of the measurements or
the identity of the operator. Full configuration and software version control
are still required for reproducible engineering traceability.

## 6. Verification approach and limitations

The original demo is fixed; it is not reproduced by the validation generator.
The generator creates a separate nominal control and an injected-deviation case
with exact timestamps and expected results. These support reproducible checks
without requiring physical tests or proprietary data. No randomness is needed.
The signal profiles are prescribed rather than physically coupled.

Use the automated tests and exact expected results in [Verification](VERIFICATION.md).
Passing software tests only verifies behavior on the defined cases. It does not
measure diagnostic sensitivity/specificity in a real vehicle population or
calibration effectiveness. Additional known reference logs, requirement-specific
criteria, independent validation, signal scaling/synchronization and an actual
SIL/HIL setup would be needed for real engineering use.
