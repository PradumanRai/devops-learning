"""QuantumShift command line interface."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .cbom import build_cbom, cbom_to_json, validate_cbom
from .models import Severity
from .pipeline import discover
from .policy import SAMPLE_POLICY, load_policy
from .risk import ScoredFinding, score_all
from .scanners.tls import AUTHORIZATION_NOTICE, scan_tls

app = typer.Typer(add_completion=False, help="Find quantum-vulnerable cryptography in your code.")
console = Console()
err_console = Console(stderr=True)

_SEV_STYLE = {"CRITICAL": "bold red", "HIGH": "red", "MEDIUM": "yellow", "LOW": "cyan",
              "INFO": "dim"}


@app.command()
def version() -> None:
    """Print the QuantumShift version."""
    typer.echo(f"quantumshift {__version__}")


@app.command()
def init(
    path: Annotated[Path, typer.Argument(help="Where to write the policy file.")] = Path("quantumshift.yml"),
    force: Annotated[bool, typer.Option("--force", help="Overwrite an existing file.")] = False,
) -> None:
    """Create a sample quantumshift.yml."""
    if path.exists() and not force:
        err_console.print(f"[red]{path} already exists (use --force to overwrite).[/red]")
        raise typer.Exit(2)
    path.write_text(SAMPLE_POLICY, encoding="utf-8")
    console.print(f"Wrote [bold]{path}[/bold]. Review the planning assumptions before relying on scores.")


def _table(scored: list[ScoredFinding]) -> Table:
    t = Table(title=f"QuantumShift findings ({len(scored)})", show_lines=False)
    for col in ("Sev", "Score", "Source", "Location", "Algorithm", "Size/Curve", "Usage", "Conf", "Rule"):
        t.add_column(col)
    for s in scored:
        f = s.finding
        t.add_row(
            f"[{_SEV_STYLE[s.severity.value]}]{s.severity.value}[/]", f"{s.score:g}", f.source.value,
            str(f.location), f.algorithm, f.key_size_or_curve or "-", f.usage.value,
            f"{f.confidence:.2f}", f.rule_id or "-",
        )
    return t


def _fail_exit(scored: list[ScoredFinding], threshold: Severity | None) -> int:
    if threshold is None:
        return 0
    return 1 if any(s.severity.rank >= threshold.rank for s in scored) else 0


@app.command()
def scan(
    path: Annotated[Path, typer.Argument(exists=True, help="File or directory to scan.")],
    policy: Annotated[Path | None, typer.Option("--policy", help="Path to quantumshift.yml.")] = None,
    cbom: Annotated[Path | None, typer.Option("--cbom", help="Write a CycloneDX CBOM to this file.")] = None,
    fail_on: Annotated[str | None, typer.Option("--fail-on", help="critical|high|medium|low|info|none")] = None,
    rules: Annotated[list[Path] | None, typer.Option("--rules", help="Extra rule directory.")] = None,
    tls: Annotated[bool, typer.Option("--tls", help="Also scan hosts listed in the policy file.")] = False,
    code_only: Annotated[bool, typer.Option("--code-only", help="Skip dependency and config scanners.")] = False,
    json_out: Annotated[bool, typer.Option("--json", help="Print findings as JSON instead of a table.")] = False,
    explain: Annotated[bool, typer.Option("--explain", help="Show the score explanation for each finding.")] = False,
) -> None:
    """Scan PATH for quantum-vulnerable cryptography."""
    try:
        pol = load_policy(policy)
    except Exception as exc:  # noqa: BLE001 - surface any config problem as a clean error
        err_console.print(f"[red]Invalid policy file:[/red] {exc}")
        raise typer.Exit(2) from exc

    findings = discover(path, pol, rules, code_only)
    if tls:
        if not pol.hosts:
            err_console.print("[yellow]--tls given but no hosts listed in the policy file; skipping.[/yellow]")
        else:
            err_console.print(f"[yellow]{AUTHORIZATION_NOTICE}[/yellow]")
            tls_findings, errors = scan_tls(pol)
            findings += tls_findings
            for e in errors:
                err_console.print(f"[red]TLS error:[/red] {e}")
    scored = score_all(findings, pol)

    if json_out:
        typer.echo(json.dumps([f.model_dump(mode="json", exclude_none=True) for f in
                               sorted((s.finding for s in scored), key=lambda f: f.sort_key())],
                              indent=2))
    else:
        console.print(_table(scored))
        if explain:
            for s in scored:
                console.print(f"[bold]{s.finding.id}[/bold] {s.explanation}")
        counts = {sev.value: sum(1 for s in scored if s.severity is sev) for sev in Severity}
        console.print("  ".join(f"{k}: {v}" for k, v in counts.items()))
        console.print(f"[dim]Z (years to quantum computer) = {pol.planning.years_to_crqc:g} is an "
                      "assumption, not a prediction. Edit quantumshift.yml to change it.[/dim]")

    if cbom is not None:
        text = cbom_to_json(build_cbom(scored))
        problems = validate_cbom(text)
        if problems:
            err_console.print(f"[red]CBOM failed schema validation:[/red] {problems[0][:300]}")
            raise typer.Exit(3)
        cbom.write_text(text, encoding="utf-8")
        err_console.print(f"CBOM written to {cbom}")

    threshold: Severity | None
    if fail_on is not None:
        threshold = None if fail_on.lower() == "none" else Severity(fail_on.upper())
    else:
        threshold = pol.fail_severity() if policy is not None else None
    raise typer.Exit(_fail_exit(scored, threshold))


if __name__ == "__main__":  # pragma: no cover
    app()
