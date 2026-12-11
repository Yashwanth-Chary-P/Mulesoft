#!/usr/bin/env python3
"""
Generate 10 loan-document test applications for the MuleSoft document-verification
module. Run this script from the Mule project ROOT directory:

    python sample.py

The script creates:
  sample-documents/APP-1001 ... APP-1010       Original test files
  data/loans/staging/APP-1001 ...              Optional generated working copies
  data/loans/verified/                         Verification destination
  data/loans/quarantine/                       Invalid-document destination
  sample-manifest.json                         Manifest using docType (not documentType)
  sample-checklist.json                        Product document rules

Only Python's standard library is required.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

ROOT = Path.cwd()
SAMPLE_ROOT = ROOT / "sample-documents"
STAGING_ROOT = ROOT / "data" / "loans" / "staging"
VERIFIED_ROOT = ROOT / "data" / "loans" / "verified"
QUARANTINE_ROOT = ROOT / "data" / "loans" / "quarantine"

# Small, structurally valid PDF with unique content for each generated document.
def make_pdf(path: Path, text: str, trailing_bytes: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_text = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = (
        "BT\n"
        "/F1 12 Tf\n"
        "50 750 Td\n"
        f"({safe_text}) Tj\n"
        "ET\n"
    ).encode("latin-1", errors="replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf.extend(f"{number} 0 obj\n".encode())
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend(f"{offset:010d} 00000 n \n".encode())
    pdf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n".encode()
    )
    if trailing_bytes:
        pdf.extend(b" " * trailing_bytes)
    path.write_bytes(pdf)


def create_pdf(folder: Path, filename: str, app_id: str, doc_type: str) -> Path:
    path = folder / filename
    make_pdf(path, f"{app_id} | {doc_type} | generated test document")
    return path


def create_application(app_id: str, scenario: str, documents: list[dict],
                       missing_folder: bool = False) -> dict:
    source_folder = SAMPLE_ROOT / app_id
    staging_folder = STAGING_ROOT / app_id
    source_folder.mkdir(parents=True, exist_ok=True)

    manifest_documents = []
    for item in documents:
        filename = item["fileName"]
        doc_type = item["docType"]
        kind = item.get("kind", "valid")

        if kind == "zero":
            source = source_folder / filename
            source.write_bytes(b"")
        elif kind == "wrong_signature":
            source = source_folder / filename
            source.write_text("This is not a PDF, although the extension says .pdf",
                              encoding="utf-8")
        elif kind == "exe":
            source = source_folder / filename
            source.write_bytes(b"MZ" + b"\x00" * 40 + b"sample executable test file")
        elif kind == "oversize":
            source = source_folder / filename
            make_pdf(source, f"{app_id} oversized {doc_type}", trailing_bytes=5 * 1024 * 1024 + 100)
        elif kind == "duplicate_of":
            source = source_folder / filename
            shutil.copy2(source_folder / item["duplicate_of"], source)
        else:
            source = create_pdf(source_folder, filename, app_id, doc_type)

        manifest_documents.append({"docType": doc_type, "fileName": filename})

    # APP-1007 has no optional staging copy; the Mule flow reads the source folder.
    if not missing_folder:
        if staging_folder.exists():
            shutil.rmtree(staging_folder)
        shutil.copytree(source_folder, staging_folder)

    return {
        "applicationId": app_id,
        "requestId": f"REQ-{app_id[-4:]}-001",
        "applicant": {
            "firstName": f"Sample{app_id[-1]}",
            "lastName": "Applicant",
            "email": f"{app_id.lower()}@example.com",
            "employmentType": "SALARIED"
        },
        "product": {
            "productCode": "HOME-LOAN-STD",
            "requestedAmount": 3500000,
            "currency": "INR",
            "tenureMonths": 180
        },
        "finances": {
            "monthlyNetIncome": 85000,
            "existingMonthlyObligations": 12000
        },
        "documentManifest": {
            "stagingFolder": f"sample-documents/{app_id}",
            "documentCount": len(manifest_documents),
            "documents": manifest_documents
        },
        "_scenario": scenario
    }


def main() -> None:
    # Recreate generated output folders, leaving the Mule project/source files untouched.
    for folder in (SAMPLE_ROOT, STAGING_ROOT, VERIFIED_ROOT, QUARANTINE_ROOT):
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir(parents=True, exist_ok=True)

    apps = {}

    # 1. Fully valid HOME-LOAN-STD application.
    apps["app1001"] = create_application(
        "APP-1001", "All required documents valid",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # 2. Missing required ADDRESS_PROOF.
    apps["app1002"] = create_application(
        "APP-1002", "Missing required address proof",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # 3. Unsupported executable disguised as a document.
    apps["app1003"] = create_application(
        "APP-1003", "Unsupported executable file",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
            {"docType": "IDENTITY_PROOF", "fileName": "malicious.exe", "kind": "exe"},
        ])

    # 4. Payslip exceeds the 5 MB product limit.
    apps["app1004"] = create_application(
        "APP-1004", "Oversized payslip",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf", "kind": "oversize"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # 5. Zero-byte bank statement.
    apps["app1005"] = create_application(
        "APP-1005", "Zero-byte bank statement",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf", "kind": "zero"},
        ])

    # 6. A text file with a .pdf extension (bad file signature).
    apps["app1006"] = create_application(
        "APP-1006", "PDF extension with invalid file signature",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
            {"docType": "PAYSLIP", "fileName": "fake_payslip.pdf", "kind": "wrong_signature"},
        ])

    # 7. No staging copy; source documents remain available for the Mule flow.
    apps["app1007"] = create_application(
        "APP-1007", "No staging copy; source folder exists",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ], missing_folder=True)

    # 8. Two byte-identical payslips to exercise duplicate SHA-256 detection.
    apps["app1008"] = create_application(
        "APP-1008", "Duplicate file content",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf",
             "kind": "duplicate_of", "duplicate_of": "payslip1.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # 9. Exceeds the product's maximum of six payslips.
    apps["app1009"] = create_application(
        "APP-1009", "Payslip count exceeds maximum",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip2.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip3.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip4.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip5.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip6.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip7.pdf"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # 10. Multiple problems in one application.
    apps["app1010"] = create_application(
        "APP-1010", "Multiple invalid/missing documents",
        [
            {"docType": "IDENTITY_PROOF", "fileName": "identity.pdf", "kind": "zero"},
            {"docType": "ADDRESS_PROOF", "fileName": "address.pdf"},
            {"docType": "PAYSLIP", "fileName": "payslip1.pdf", "kind": "wrong_signature"},
            {"docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf"},
        ])

    # Remove the helper scenario key from the API manifest payload.
    for app in apps.values():
        app.pop("_scenario", None)

    manifest_path = ROOT / "sample-manifest.json"
    manifest_json = json.dumps(apps, indent=2)
    manifest_path.write_text(manifest_json, encoding="utf-8")
    (ROOT / "src" / "main" / "resources" / "sample-manifest.json").write_text(
        manifest_json, encoding="utf-8"
    )

    checklist = {
        "HOME-LOAN-STD": {
            "IDENTITY_PROOF": {"min": 1, "max": 1, "maxSizeMB": 5,
                               "extensions": ["pdf", "jpg", "jpeg"]},
            "ADDRESS_PROOF": {"min": 1, "max": 1, "maxSizeMB": 5,
                              "extensions": ["pdf", "jpg", "jpeg"]},
            "PAYSLIP": {"min": 2, "max": 6, "maxSizeMB": 5,
                        "extensions": ["pdf"]},
            "BANK_STATEMENT": {"min": 1, "max": 3, "maxSizeMB": 20,
                               "extensions": ["pdf"]},
            "PROPERTY_PAPERS": {"min": 0, "max": 5, "maxSizeMB": 20,
                                "extensions": ["pdf"]}
        },
        "PERSONAL-LOAN": {
            "IDENTITY_PROOF": {"min": 1, "max": 1, "maxSizeMB": 5,
                               "extensions": ["pdf", "jpg", "jpeg"]},
            "PAYSLIP": {"min": 1, "max": 3, "maxSizeMB": 5,
                        "extensions": ["pdf"]}
        }
    }
    checklist_json = json.dumps(checklist, indent=2)
    (ROOT / "sample-checklist.json").write_text(checklist_json, encoding="utf-8")
    (ROOT / "src" / "main" / "resources" / "sample-checklist.json").write_text(
        checklist_json, encoding="utf-8"
    )

    readme = f"""Generated loan document test data

Run from the Mule project root:
    python sample.py

Sample originals:
    {SAMPLE_ROOT}

Working staging folders:
    {STAGING_ROOT}

Output folders (created empty):
    {VERIFIED_ROOT}
    {QUARANTINE_ROOT}

Manifest:
    {manifest_path}

Checklist:
    {ROOT / 'sample-checklist.json'}

Test scenarios:
  APP-1001: all required documents valid
  APP-1002: missing ADDRESS_PROOF
  APP-1003: unsupported .exe file
  APP-1004: payslip larger than 5 MB
  APP-1005: zero-byte bank statement
  APP-1006: .pdf file with invalid signature
  APP-1007: source folder exists; no staging copy is generated
  APP-1008: duplicate file content (same SHA-256)
  APP-1009: seven payslips (maximum is six)
  APP-1010: multiple invalid/missing document conditions

Important:
- The manifest uses the field name docType, matching the supplied sample manifest.
- APP-1007 has source originals under sample-documents; the Mule flow reads them directly.
- These are test-only synthetic documents, not real customer records.
"""
    (ROOT / "sample-data-README.txt").write_text(readme, encoding="utf-8")

    print("Sample data generated successfully.")
    print(f"Project root : {ROOT}")
    print(f"Originals    : {SAMPLE_ROOT}")
    print(f"Staging      : {STAGING_ROOT}")
    print(f"Verified     : {VERIFIED_ROOT}")
    print(f"Quarantine   : {QUARANTINE_ROOT}")
    print(f"Manifest     : {manifest_path}")
    print(f"Checklist    : {ROOT / 'sample-checklist.json'}")
    print("Applications: APP-1001 through APP-1010")


if __name__ == "__main__":
    main()
