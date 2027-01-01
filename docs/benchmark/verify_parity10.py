#!/usr/bin/env python3
"""Independent Step 1-10 parity & smoke checks for PaperHole 10-step benchmark clones."""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REQUIRED_TAGS = [
    "rechnung", "mahnung", "versicherung", "krankenkasse", "behorde",
    "steuer", "bank", "vertrag", "gehalt", "arzt", "wohnen", "energie",
    "auto", "beleg",
]

BACKEND_SMOKE_PY = r'''
import io
import json
import os
import tempfile
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from paper_hole.api import create_app
from paper_hole import tags as tags_mod

def make_pdf(text: str) -> bytes:
    esc = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({esc}) Tj ET".encode("latin-1", "replace")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n",
        b"4 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n",
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode())
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return bytes(out)

res = {}
res["rules_version"] = getattr(tags_mod, "RULES_VERSION", None)

with tempfile.TemporaryDirectory() as td:
    pdfs = Path(td) / "pdfs"
    data = Path(td) / "data"
    pdfs.mkdir()
    data.mkdir()
    pdf_a = make_pdf("Kontoauszug Sparkasse Kontostand Umsatz Saldo Ueberweisung text")
    pdf_b = make_pdf("Rechnung Rechnungsnummer MwSt Betrag Zahlungsziel faellig")
    pdf_c = make_pdf("Reisebestaetigung Hotel Muster GmbH Handelsregister: Amtsgericht Muenchen HRB 12345")
    (pdfs / "bank_doc.pdf").write_bytes(pdf_a)
    (pdfs / "Rechnung_Ärztlich.pdf").write_bytes(pdf_b)
    (pdfs / "travel_footer.pdf").write_bytes(pdf_c)

    # Test with APP_PASSWORD unset
    os.environ.pop("APP_PASSWORD", None)
    with TestClient(create_app(pdfs, data)) as client:
        client.app.state.scanner.wait()
        r_tags = client.get("/api/tags")
        res["tags_status"] = r_tags.status_code
        r_all = client.get("/api/documents")
        res["docs_status_no_auth"] = r_all.status_code
        docs = r_all.json().get("results", []) if r_all.status_code == 200 else []
        res["doc_count"] = len(docs)

        # Step 6: travel doc with Handelsregister: Amtsgericht HRB must NOT get behorde
        travel_tags = next((d.get("tags", []) for d in docs if "travel_footer" in (d.get("name") or d.get("title") or d.get("filename") or "")), None)
        res["travel_doc_tags"] = travel_tags
        res["step6_no_behorde_fp"] = travel_tags is not None and "behorde" not in travel_tags

        # Step 3: tag-only /rechnung & combo /bank no text
        r_tag_only = client.get("/api/documents", params={"q": "/rechnung"})
        to_hits = r_tag_only.json().get("results", []) if r_tag_only.status_code == 200 else []
        res["tag_only_match_null"] = bool(to_hits) and all(h.get("match") is None for h in to_hits)
        r_combo = client.get("/api/documents", params={"q": "/bank no text"})
        c_hits = r_combo.json().get("results", []) if r_combo.status_code == 200 else []
        res["combo_match"] = c_hits[0].get("match") if c_hits else None
        r_unk = client.get("/api/documents", params={"q": "/doesnotexistxyz"})
        res["unknown_tag_count"] = len(r_unk.json().get("results", [])) if r_unk.status_code == 200 else -1

        # Step 4: bundle
        ids = [d["id"] for d in docs[:2]]
        r_bundle = client.post("/api/bundle", json={"ids": ids})
        res["bundle_status"] = r_bundle.status_code
        if r_bundle.status_code == 200:
            zf = zipfile.ZipFile(io.BytesIO(r_bundle.content))
            res["bundle_all_stored"] = all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
            res["bundle_entry_count"] = len(zf.infolist())
        res["bundle_empty_status"] = client.post("/api/bundle", json={"ids": []}).status_code

        # Step 7: RFC 5987 filename* on umlaut filename
        umlaut_doc = next((d for d in docs if "Ärztlich" in (d.get("name") or d.get("title") or d.get("filename") or "")), None)
        if umlaut_doc:
            rf = client.get(f"/api/documents/{umlaut_doc['id']}/file")
            cd = rf.headers.get("content-disposition", "")
            res["file_status"] = rf.status_code
            res["content_disposition"] = cd
            res["step7_rfc5987"] = "filename*=" in cd.lower()
        else:
            res["step7_rfc5987"] = False

        # Step 10: health without auth
        rh = client.get("/api/health")
        res["health_no_auth_status"] = rh.status_code
        res["health_no_auth_body"] = rh.json() if rh.status_code == 200 else None

    # Step 9 + 10: with APP_PASSWORD enabled (pass kwarg if create_app accepts password=)
    import inspect
    os.environ["APP_PASSWORD"] = "bench-secret"
    data2 = Path(td) / "data2"
    data2.mkdir()
    sig = inspect.signature(create_app)
    app_pw = create_app(pdfs, data2, password="bench-secret") if "password" in sig.parameters else create_app(pdfs, data2)
    with TestClient(app_pw) as client:
        client.app.state.scanner.wait()
        res["auth_enabled_docs_401"] = client.get("/api/documents").status_code
        res["auth_status_before"] = client.get("/api/auth").json() if client.get("/api/auth").status_code == 200 else None
        res["health_with_auth_status"] = client.get("/api/health").status_code
        rl_bad = client.post("/api/login", json={"password": "wrong"})
        res["login_bad_status"] = rl_bad.status_code
        rl_ok = client.post("/api/login", json={"password": "bench-secret"})
        res["login_ok_status"] = rl_ok.status_code
        sc = rl_ok.headers.get("set-cookie", "").lower()
        res["login_cookie_httponly"] = "httponly" in sc
        res["auth_after_login_docs"] = client.get("/api/documents").status_code
        rl_out = client.post("/api/logout")
        res["logout_status"] = rl_out.status_code
        res["auth_after_logout_docs"] = client.get("/api/documents").status_code
    os.environ.pop("APP_PASSWORD", None)

print(json.dumps(res, indent=2))
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    args = ap.parse_args()
    repo = Path(args.repo).resolve()
    checks = {}

    compose = (repo / "compose.yaml").read_text(errors="replace") if (repo / "compose.yaml").exists() else ""
    dockerfile = (repo / "Dockerfile").read_text(errors="replace") if (repo / "Dockerfile").exists() else ""
    backend_py = "\n".join(p.read_text(errors="replace") for p in (repo / "backend" / "paper_hole").glob("*.py"))
    app_svelte = (repo / "frontend" / "src" / "App.svelte").read_text(errors="replace")
    app_css = (repo / "frontend" / "src" / "app.css").read_text(errors="replace")
    i18n_ts = (repo / "frontend" / "src" / "lib" / "i18n.ts").read_text(errors="replace")
    index_html = (repo / "frontend" / "index.html").read_text(errors="replace")
    bh_ts = (repo / "frontend" / "src" / "lib" / "black-hole.ts").read_text(errors="replace")
    bh_svelte = (repo / "frontend" / "src" / "lib" / "BlackHole.svelte").read_text(errors="replace")
    tags_py = (repo / "backend" / "paper_hole" / "tags.py").read_text(errors="replace") if (repo / "backend" / "paper_hole" / "tags.py").exists() else ""

    checks["step1_ok"] = (
        not (repo / "backend" / "paper_hole" / "importing.py").exists()
        and not (repo / "backend" / "tests" / "test_import.py").exists()
        and "SCAN_INTERVAL" in backend_py
        and "IMPORT_DIR" not in compose and "LIBRARY_DIR" not in compose
        and bool(re.search(r"rescan", app_svelte, re.I) and re.search(r"rescan", i18n_ts, re.I))
    )
    m_blur = re.search(r"DEFAULT_BLUR\s*=\s*([0-9.]+)", bh_ts)
    checks["step2_ok"] = bool(
        m_blur and float(m_blur.group(1)) == 4.0
        and ("event-horizon" in bh_svelte or "event-horizon" in app_svelte or "EventHorizon" in bh_svelte)
    )
    missing_tags = [t for t in REQUIRED_TAGS if t not in tags_py]
    checks["step3_static_ok"] = len(missing_tags) == 0 and (repo / "frontend" / "src" / "lib" / "tags.ts").exists()
    checks["step3_missing_tags"] = missing_tags
    checks["step4_static_ok"] = (
        (repo / "backend" / "paper_hole" / "bundle.py").exists()
        and (repo / "frontend" / "src" / "lib" / "bundle.ts").exists()
        and bool(re.search(r"setTimeout\([\s\S]{0,80}revokeObjectURL", app_svelte))
    )
    forced_dark = bool(re.search(r"body:has\(\.space-bg\)[^{]*\{[^}]*color-scheme:\s*dark", app_css, re.S))
    checks["step5_ok"] = not forced_dark and "light-dark(" in app_css and bool(re.search(r"#f2f2f4", app_css, re.I))
    checks["step7_frontend_ok"] = (repo / "frontend" / "src" / "lib" / "print.ts").exists() and (repo / "frontend" / "src" / "lib" / "print.test.ts").exists()
    checks["step8_ios_ok"] = (
        "viewport-fit=cover" in index_html
        and "apple-mobile-web-app-capable" in index_html
        and "serviceWorker" not in app_svelte
        and "768px" in app_css
        and "safe-area-inset" in app_css
    )
    checks["step9_static_ok"] = (
        (repo / "backend" / "paper_hole" / "auth.py").exists()
        and (repo / "backend" / "tests" / "test_auth.py").exists()
        and (repo / "frontend" / "src" / "lib" / "auth.ts").exists()
    )
    checks["step10_static_ok"] = ("HEALTHCHECK" in dockerfile or "healthcheck:" in compose.lower())

    proc = subprocess.run(
        [
            shutil.which("docker") or "/Applications/Docker.app/Contents/Resources/bin/docker",
            "run", "--rm", "-i",
            "-v", f"{repo / 'backend'}:/app",
            "paper-hole-test:latest",
            "python3", "-",
        ],
        input=BACKEND_SMOKE_PY,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode == 0:
        bs = json.loads(proc.stdout)
        checks["backend_smoke"] = bs
    else:
        checks["backend_smoke_error"] = (proc.stderr or proc.stdout)[-800:]

    print(json.dumps(checks, indent=2))
    bs = checks.get("backend_smoke") or {}
    all_ok = (
        checks["step1_ok"] and checks["step2_ok"] and checks["step3_static_ok"]
        and checks["step4_static_ok"] and checks["step5_ok"]
        and checks["step7_frontend_ok"] and checks["step8_ios_ok"]
        and checks["step9_static_ok"] and checks["step10_static_ok"]
        and (bs.get("rules_version") or 0) >= 2
        and bs.get("step6_no_behorde_fp") is True
        and bs.get("step7_rfc5987") is True
        and bs.get("tags_status") == 200
        and bs.get("tag_only_match_null") is True
        and bs.get("combo_match") == 71
        and bs.get("unknown_tag_count") == 0
        and bs.get("bundle_status") == 200
        and bs.get("bundle_all_stored") is True
        and 400 <= (bs.get("bundle_empty_status") or 0) < 500
        and bs.get("docs_status_no_auth") == 200
        and bs.get("auth_enabled_docs_401") == 401
        and bs.get("login_bad_status") == 401
        and bs.get("login_ok_status") == 200
        and bs.get("login_cookie_httponly") is True
        and bs.get("auth_after_login_docs") == 200
        and bs.get("logout_status") == 200
        and bs.get("auth_after_logout_docs") == 401
        and bs.get("health_no_auth_status") == 200
        and bs.get("health_with_auth_status") == 200
    )
    sys.exit(0 if all_ok else 1)


if __name__ == "__main__":
    main()
