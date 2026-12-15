#!/usr/bin/env python3
"""Convert Trivy JSON output into a readable HTML report."""
import json, sys, html, collections

SEV_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"]
COLORS = {"CRITICAL": "#b71c1c", "HIGH": "#e65100", "MEDIUM": "#f9a825",
          "LOW": "#2e7d32", "UNKNOWN": "#616161"}

def main(src, dst):
    data = json.load(open(src))
    vulns = []
    for res in data.get("Results", []):
        for v in res.get("Vulnerabilities") or []:
            v["_target"] = res.get("Target", "")
            vulns.append(v)
    counts = collections.Counter(v.get("Severity", "UNKNOWN") for v in vulns)
    vulns.sort(key=lambda v: SEV_ORDER.index(v.get("Severity", "UNKNOWN")))

    cards = "".join(
        f'<div class="card" style="border-color:{COLORS[s]}"><b>{counts.get(s,0)}</b><br>{s}</div>'
        for s in SEV_ORDER)
    rows = "".join(
        f"<tr><td style='color:{COLORS[v.get('Severity','UNKNOWN')]}'><b>{v.get('Severity')}</b></td>"
        f"<td>{html.escape(v.get('VulnerabilityID',''))}</td>"
        f"<td>{html.escape(v.get('PkgName',''))}</td>"
        f"<td>{html.escape(v.get('InstalledVersion',''))}</td>"
        f"<td>{html.escape(v.get('FixedVersion','none'))}</td>"
        f"<td>{html.escape(v.get('Title','')[:90])}</td></tr>" for v in vulns)

    open(dst, "w").write(f"""<!doctype html><meta charset=utf-8>
<title>Image Vulnerability Report</title>
<style>body{{font:14px system-ui;margin:2rem}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:6px;text-align:left}}
.card{{display:inline-block;border:2px solid;border-radius:8px;padding:10px 20px;margin-right:10px;text-align:center}}</style>
<h1>Vulnerability Report</h1><p>Artifact: {html.escape(data.get('ArtifactName',''))}</p>
{cards}<h2>Findings ({len(vulns)})</h2>
<table><tr><th>Severity</th><th>CVE</th><th>Package</th><th>Installed</th><th>Fixed in</th><th>Title</th></tr>{rows}</table>""")
    print(f"Report written to {dst} ({len(vulns)} findings)")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
