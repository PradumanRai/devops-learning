from quantumshift.models import Family, Finding, Location, Severity, Source, Usage
from quantumshift.policy import DataClass, Policy
from quantumshift.risk import Mosca, load_weights, mosca_factor, score_all, score_finding


def _finding(path: str = "src/app.py", usage: Usage = Usage.KEY_EXCHANGE,
             family: Family = Family.RSA, **meta: str) -> Finding:
    return Finding(id="QS-X", source=Source.CODE, location=Location(file=path, line=1),
                   algorithm="RSA", family=family, usage=usage, confidence=1.0, metadata=meta)


def _policy(retention: float) -> Policy:
    return Policy(data_classes={"default": DataClass(retention_years=retention, sensitivity="high")})


def test_retention_changes_priority_and_explanation() -> None:
    w = load_weights()
    short = score_finding(_finding(), _policy(1), w)
    long = score_finding(_finding(), _policy(25), w)
    assert long.score > short.score
    assert long.mosca.at_risk and not short.mosca.at_risk
    assert "AT RISK" in long.explanation and "not yet at risk" in short.explanation
    assert "X=25y" in long.explanation and "Z=15y" in long.explanation


def test_ranking_order_follows_retention_rule() -> None:
    pol = Policy(
        data_classes={"default": DataClass(retention_years=2, sensitivity="medium"),
                      "pii": DataClass(retention_years=30, sensitivity="high")},
        path_rules=[{"glob": "src/pay/*", "data_class": "pii"}],  # type: ignore[list-item]
    )
    a, b = _finding("src/other/a.py"), _finding("src/pay/b.py")
    ranked = score_all([a, b], pol)
    assert ranked[0].finding.location.file == "src/pay/b.py"


def test_changing_z_assumption_changes_result() -> None:
    f = _finding()
    optimistic = Policy(planning={"years_to_crqc": 40})  # type: ignore[arg-type]
    pessimistic = Policy(planning={"years_to_crqc": 8})  # type: ignore[arg-type]
    w = load_weights()
    assert score_finding(f, pessimistic, w).score > score_finding(f, optimistic, w).score


def test_mosca_inequality() -> None:
    assert Mosca(x_retention_years=10, y_migration_years=5, z_years_to_crqc=12).at_risk
    assert not Mosca(x_retention_years=5, y_migration_years=5, z_years_to_crqc=15).at_risk
    assert 0.6 <= mosca_factor(Mosca(x_retention_years=30, y_migration_years=5, z_years_to_crqc=15)) <= 1


def test_key_exchange_outranks_signature_and_hybrid_is_info() -> None:
    w, pol = load_weights(), _policy(20)
    kex = score_finding(_finding(usage=Usage.KEY_EXCHANGE), pol, w)
    sig = score_finding(_finding(usage=Usage.SIGNATURE), pol, w)
    assert kex.score > sig.score
    hybrid = score_finding(_finding(hybrid="true"), pol, w)
    assert hybrid.score == 0 and hybrid.severity is Severity.INFO


def test_weights_are_configurable(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import yaml

    data = yaml.safe_load(load_weights.__globals__["resources"].files("quantumshift")
                          .joinpath("data/risk_weights.yml").read_text())
    data["vulnerability"]["RSA"] = 0.1
    p = tmp_path / "w.yml"
    p.write_text(yaml.safe_dump(data))
    pol = _policy(20)
    assert score_finding(_finding(), pol, load_weights(p)).score < \
        score_finding(_finding(), pol, load_weights()).score
