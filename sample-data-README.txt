Generated loan document test data

Run from the Mule project root:
    python sample.py

Sample originals:
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\sample-documents

Working staging folders:
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\data\loans\staging

Output folders (created empty):
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\data\loans\verified
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\data\loans\quarantine

Manifest:
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\sample-manifest.json

Checklist:
    C:\Users\poloj\AnypointStudio\studio-workspace\document-verification\sample-checklist.json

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
