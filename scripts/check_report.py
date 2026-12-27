"""Generate an example engineering report from the supplied synthetic CSV."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path

from src.analysis import detect_anomalies
from src.config import AnalysisConfig
from src.data_io import load_csv, validate_data
from src.report import generate_report


def main():
    project = Path(__file__).resolve().parents[1]
    source = project / "data" / "synthetic_powertrain.csv"
    content = source.read_bytes()
    clean, issues = validate_data(load_csv(BytesIO(content)))
    config = AnalysisConfig()
    events, rules = detect_anomalies(clean, config)

    report = generate_report(
        source.name, clean, issues, config, events, rules,
        source_kind="Synthetic demo", source_sha256=sha256(content).hexdigest(),
    )
    output = project / "outputs" / "reports"
    output.mkdir(parents=True, exist_ok=True)
    path = output / "powertrain_engineering_report.html"
    path.write_text(report, encoding="utf-8")
    print(f"Report saved: {path.relative_to(project)}")
    print(f"Operating events: {len(events)} | Data-quality issues: {len(issues)}")
    print(f"Report size: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
