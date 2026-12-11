# Document Verification Service — Banking Loan Application Processing System

![Mule Runtime](https://img.shields.io/badge/Mule%20Runtime-4.13.0-00A0DF?style=flat-square)
![Java](https://img.shields.io/badge/Java-17-ED8B00?style=flat-square)
![DataWeave](https://img.shields.io/badge/DataWeave-2.0-2B5B84?style=flat-square)
![RAML](https://img.shields.io/badge/API%20Spec-RAML%201.0-6A5ACD?style=flat-square)
![MUnit](https://img.shields.io/badge/Testing-MUnit%203.7.5-2E8B57?style=flat-square)

---

## Table of Contents

1. [Project Title and Overview](#1-project-title-and-overview)
2. [Key Features](#2-key-features)
3. [System Architecture](#3-system-architecture)
4. [Technology Stack](#4-technology-stack)
5. [Project Modules](#5-project-modules)
6. [End-to-End Workflow](#6-end-to-end-workflow)
7. [Project Directory Structure](#7-project-directory-structure)
8. [Prerequisites](#8-prerequisites)
9. [Installation and Configuration](#9-installation-and-configuration)
10. [API Documentation](#10-api-documentation)
11. [Database Design](#11-database-design)
12. [Security and Error Handling](#12-security-and-error-handling)
13. [Testing and Validation](#13-testing-and-validation)
14. [Deployment](#14-deployment)
15. [Known Limitations and Future Enhancements](#15-known-limitations-and-future-enhancements)
16. [Contributors](#16-contributors)
17. [License](#17-license)

---

## 1. Project Title and Overview

### Document Verification Service (Module 2 — Loan Processing Pipeline)

The **Document Verification Service** is a standalone **MuleSoft (Mule 4.13.0)** microservice developed for the **Cognizant NPN MuleSoft Hackathon — Banking Loan Application Processing** problem statement.

> **Repository Scope Notice:** This repository contains **only the standalone Document Verification module (Member 2)**. It does **not** implement the broader multi-module banking platform components—such as loan intake orchestration, ActiveMQ/JMS message queues (`loan.verification.queue`, `loan.scoring.queue`, `loan.decision.queue`), database persistence, EMI/affordability calculation, credit scorecard evaluation, final loan decisions (`APPROVED`, `DECLINED`, `REFERRED`, `DOCUMENTS_MISSING`), or applicant email notifications. Instead, it exposes a synchronous REST API (`POST /verify` and `GET /health`) that acts as the automated document gatekeeper before downstream underwriting.

### Business Problem

Loan applications require multiple supporting documents (identity proof, address proof, payslips, bank statements, and optional property papers) that vary by loan product. Manual verification of completeness, file integrity, size limits, spoofed file extensions, and duplicate uploads is slow, error-prone, and creates downstream underwriting bottlenecks.

### Project Objectives

- Automate validation of physical loan document packages against product-specific checklist rules.
- Verify real file content (binary magic bytes and SHA-256 checksums) rather than trusting filenames alone.
- Isolate invalid, corrupted, oversized, spoofed, or duplicate documents into a dedicated quarantine directory while moving compliant documents to a verified custody directory.
- Return a deterministic, machine-readable JSON verification report (`DOCUMENTS_VERIFIED` or `DOCUMENTS_INCOMPLETE`) suitable for upstream intake and downstream underwriting integration.

---

## 2. Key Features

All features listed below are implemented in [document-verification.xml](src/main/mule/document-verification.xml) and [evaluate.dwl](src/main/resources/dwl/evaluate.dwl):

- **Health Check and Verification Endpoints:** Exposes `GET /health` and `POST /verify` over HTTP on port `8082`.
- **Flexible Request Ingestion:** Supports full `documentManifest` objects, array-based manifests, top-level `documents` arrays, or minimal `{ "applicationId", "productCode" }` payloads with automatic fallback lookup against [sample-manifest.json](src/main/resources/sample-manifest.json).
- **Product-Specific Checklist Rules:** Dynamically loads validation rules by `productCode` (`HOME-LOAN-STD`, `PERSONAL-LOAN`) from [sample-checklist.json](src/main/resources/sample-checklist.json), enforcing per-category `min`, `max`, `maxSizeMB`, and allowed `extensions`.
- **Empty and Unreadable File Detection:** Catches zero-byte files (`ZERO_LENGTH`) and I/O read failures (`UNREADABLE`) inside scoped `<try>` blocks without crashing the entire batch evaluation.
- **Manifest Reconciliation:** Flags physical files present in the application folder that are missing from the declared manifest or lack valid checklist rules (`MANIFEST_MISMATCH`).
- **Extension and Magic-Byte Signature Validation:** Validates lowercase file extensions (`UNSUPPORTED_TYPE`) and verifies binary file headers (`25504446` / `%PDF` for PDFs; `FFD8FF` for JPG/JPEG) to catch disguised executables or text files (`INVALID_SIGNATURE`).
- **File Size Enforcement:** Converts product `maxSizeMB` limits to bytes (`maxSizeMB * 1048576`) and rejects oversized uploads (`FILE_TOO_LARGE`).
- **SHA-256 Hashing and Duplicate Detection:** Computes a cryptographic `SHA-256` digest for every readable file using DataWeave `dw::Crypto::hashWith`, checks optional expected manifest checksums (`CHECKSUM_MISMATCH`), and detects byte-identical duplicate uploads across filenames (`DUPLICATE_DOCUMENT`).
- **Category Cardinality Checks:** Rejects excess documents beyond `rule.max` (`MAX_DOCUMENTS_EXCEEDED`) and reports missing mandatory document types where valid files are below `rule.min` (`MISSING_REQUIRED_DOCUMENT`).
- **Verified Custody and Quarantine Routing:** Physically moves valid files via `<file:move>` into `data/loans/verified/{applicationId}` and invalid files into `data/loans/quarantine/{applicationId}`.

---

## 3. System Architecture

### 3.1 Implemented Standalone Module Architecture

Currently, the service operates as a self-contained synchronous HTTP-to-Filesystem Mule application:

```mermaid
flowchart LR
    Client["HTTP Client / Upstream Intake API"] -->|"GET /health or POST /verify (JSON)"| Listener["HTTP Listener :8082"]
    Listener --> ValidateReq{"applicationId present?"}
    ValidateReq -- No --> Err400["400 INVALID_REQUEST"]
    ValidateReq -- Yes --> Checklist["load-checklist-flow\n(classpath sample-checklist.json)"]
    Checklist --> Inspect["inspect-files-flow\n(File Connector list + read + SHA-256)"]
    Inspect -->|"sample-documents/{applicationId}"| DiskSrc[("Local Staging Source")]
    Inspect --> Evaluate["evaluate-documents-flow\n(dwl/evaluate.dwl)"]
    Evaluate --> Move["move-files-flow\n(File Connector move)"]
    Move --> Verified[("data/loans/verified/{applicationId}")]
    Move --> Quarantine[("data/loans/quarantine/{applicationId}")]
    Move --> BuildResp["build-response-flow"]
    BuildResp -->|"200 OK or 404 FOLDER_NOT_FOUND"| Client
```

### 3.2 Proposed Banking Loan Processing Integration Architecture

In the broader **Banking Loan Application Processing** target design (external to this repository), this service sits between Loan Application Intake and Credit Scoring/Underwriting:

```mermaid
flowchart TB
    subgraph Implemented ["Implemented in This Repository (Member 2)"]
        DocVerify["Document Verification API\n(HTTP POST /verify -> File Custody)"]
    end

    subgraph Proposed ["Proposed External Team Modules (Not Implemented Here)"]
        Intake["Module 1: Loan Intake API\n(Intake, Schema Validation, Idempotency)"]
        QVerify[/"JMS Queue: loan.verification.queue"/]
        QScore[/"JMS Queue: loan.scoring.queue"/]
        Scoring["Module 3: Credit Scoring Service\n(EMI, Affordability, Scorecard Rules)"]
        QDecision[/"JMS Queue: loan.decision.queue"/]
        Decision["Module 4: Decision & Notification\n(APPROVED / DECLINED / REFERRED / DOCUMENTS_MISSING\n+ Email + Underwriting Digest)"]
        DB[("Shared Loan & Audit DB")]
    end

    Intake -->|"Synchronous HTTP POST /verify\n(or via JMS bridge)"| DocVerify
    Intake -.->|"Proposed Async Event"| QVerify
    QVerify -.-> DocVerify
    DocVerify -.->|"DOCUMENTS_VERIFIED"| QScore
    DocVerify -.->|"DOCUMENTS_INCOMPLETE -> DOCUMENTS_MISSING"| QDecision
    QScore -.-> Scoring
    Scoring -.-> QDecision
    QDecision -.-> Decision
    DocVerify -.->|"Proposed Audit Log"| DB
    Decision -.->|"Audit & Status"| DB
```

---

## 4. Technology Stack

Verified from [pom.xml](pom.xml) and [mule-artifact.json](mule-artifact.json):

| Category | Technology / Artifact | Version | Purpose |
| :--- | :--- | :--- | :--- |
| Runtime | MuleSoft Mule Runtime | `4.13.0` | Core integration engine |
| Language / JVM | Java SE | `17` | Target JVM specification |
| Transformation | DataWeave (`dw::core::Binaries`, `dw::Crypto`) | `2.0` | Rules evaluation, hex inspection, SHA-256 hashing |
| HTTP Transport | `mule-http-connector` | `1.12.1` | Exposes `/health` and `/verify` HTTP endpoints |
| File I/O | `mule-file-connector` | `1.5.7` | Lists, reads, and moves documents on local storage |
| Sockets | `mule-sockets-connector` | `1.2.10` | Included connector dependency in `pom.xml` |
| API Design | RAML | `1.0` | API contract & schemas under `src/main/resources/api/` |
| Build Tool | Apache Maven (`mule-maven-plugin`) | `4.10.3` | Packaging (`mule-application`) and lifecycle management |
| Testing | MUnit (`munit-runner`, `munit-tools`, `munit-maven-plugin`) | `3.7.5` | Automated flow unit testing and HTML coverage |
| Assertions | `org.mule.weave:assertions` | `1.3.1` | DataWeave/MUnit test assertions |
| Fixture Generator | Python 3 (standard library) | `3.x` | Generates synthetic `APP-1001`..`APP-1010` test files |

---

## 5. Project Modules

This repository is a single Mule application organized into cohesive subflows and supporting components inside [document-verification.xml](src/main/mule/document-verification.xml):

| Component / Subflow | Responsibility | Inputs | Outputs | Dependencies |
| :--- | :--- | :--- | :--- | :--- |
| `health-flow` | Liveness check endpoint (`GET /health`) | HTTP `GET` request | `{ "status": "UP", "service": "document-verification" }` | `HTTP_Listener_config` |
| `verify-documents-flow` | Entry point (`POST /verify`), variable extraction, `applicationId` validation, orchestration | JSON request payload | Final verification JSON (`200`, `400`, or `404`) | `sample-manifest.json`, all 5 subflows |
| `load-checklist-flow` | Loads product validation rules | `vars.productCode` | `vars.checklist`, `vars.rules` | `sample-checklist.json` |
| `inspect-files-flow` | Lists physical files, reads binary bytes, computes SHA-256 and hex signature | `vars.stagingFolder` | `vars.stagingFolderFound`, `vars.stagedFiles`, `vars.fileInfos` | `File_Config` (`file:list`, `file:read`) |
| `evaluate-documents-flow` | Evaluates files against manifest and product checklist rules | `vars.rules`, `vars.manifest`, `vars.inspected`, `vars.folderFound` | `vars.evaluation` | `src/main/resources/dwl/evaluate.dwl` |
| `move-files-flow` | Moves passing files to `verified/` and failing files to `quarantine/` | `vars.evaluation.verifiedDocsToMove`, `vars.evaluation.invalidDocsToMove` | Updated filesystem folders | `File_Config` (`file:move`) |
| `build-response-flow` | Shapes external JSON response and resolves `404` vs `200` status | `vars.evaluation` | JSON `VerificationResponse`, `vars.httpStatus` | `vars.evaluation` |
| `sample.py` | Offline test data synthesizer | CLI invocation (`python sample.py`) | `APP-1001`..`APP-1010` files, manifests, checklists | Python 3 standard library |

---

## 6. End-to-End Workflow

### Request & Verification Lifecycle

```mermaid
sequenceDiagram
    autonumber
    actor Client as Client / Upstream Service
    participant API as verify-documents-flow
    participant Rules as load-checklist-flow
    participant Files as inspect-files-flow
    participant DWL as evaluate.dwl
    participant Mover as move-files-flow
    participant Resp as build-response-flow

    Client->>API: POST /verify { applicationId, productCode, [documentManifest] }
    API->>API: Extract applicationId, productCode, manifestDocs, stagingFolder

    alt applicationId is empty or missing
        API-->>Client: 400 Bad Request { status: "ERROR", errorCode: "INVALID_REQUEST" }
    else applicationId is valid
        API->>Rules: flow-ref load-checklist-flow
        Rules-->>API: vars.rules (from sample-checklist.json)

        API->>Files: flow-ref inspect-files-flow
        alt Staging folder missing (FILE:ILLEGAL_PATH)
            Files-->>API: stagingFolderFound = false, fileInfos = []
        else Staging folder exists
            loop For each non-directory file
                Files->>Files: file:read -> SHA-256 + hex signature + sizeBytes
                Note over Files: Unreadable file caught via on-error-continue -> readable=false
            end
            Files-->>API: vars.fileInfos
        end

        API->>DWL: evaluate-documents-flow
        DWL-->>API: vars.evaluation (verified, missing, invalid, reasonCodes, move lists)

        API->>Mover: flow-ref move-files-flow
        alt file:move succeeds
            Mover->>Mover: Move valid -> verifiedDir, invalid -> quarantineDir
            Mover-->>API: Completed
        else file:move throws I/O error
            Mover--xAPI: on-error-propagate -> HTTP 500
        end

        API->>Resp: flow-ref build-response-flow
        alt reasonCodes contains FOLDER_NOT_FOUND
            Resp-->>Client: 404 Not Found (DOCUMENTS_INCOMPLETE + FOLDER_NOT_FOUND)
        else Folder existed
            Resp-->>Client: 200 OK (DOCUMENTS_VERIFIED or DOCUMENTS_INCOMPLETE)
        end
    end
```

### Decision & Validation Priority Order

Each physical file in `sample-documents/{applicationId}` is evaluated in [evaluate.dwl](src/main/resources/dwl/evaluate.dwl) and stops at the **first** failing check:

1. `UNREADABLE` — `file:read` failed in `inspect-files-flow`.
2. `ZERO_LENGTH` — File size is `0` bytes.
3. `MANIFEST_MISMATCH` — Filename is absent from the manifest, missing `docType`, or `docType` has no rule in the product checklist.
4. `UNSUPPORTED_TYPE` — File extension is not in `rule.extensions`.
5. `INVALID_SIGNATURE` — File hex header does not match `25504446` (`.pdf`) or `FFD8FF` (`.jpg`/`.jpeg`).
6. `FILE_TOO_LARGE` — File size exceeds `rule.maxSizeMB * 1048576` bytes.
7. `CHECKSUM_MISMATCH` — Actual SHA-256 differs from optional `entry.sha256` / `entry.checksum` in the manifest.
8. `DUPLICATE_DOCUMENT` — Another earlier valid file in the same application shares the exact same SHA-256 hash.
9. `MAX_DOCUMENTS_EXCEEDED` — Valid files for that `docType` have already reached `rule.max`.

After per-file checks, any product category where valid file count `< rule.min` is added to `missingDocuments` and triggers `MISSING_REQUIRED_DOCUMENT`.

---

## 7. Project Directory Structure

Generated build directories (`target/`), IDE metadata (`.settings/`, `.vscode/`, `.tooling-project/`, `.mule/`), and empty scaffold directories (`src/main/java/`, `src/test/java/`) are excluded below:

```text
document-verification/
├── pom.xml                                        # Maven POM (Mule 4.13.0, connectors, MUnit 3.7.5)
├── mule-artifact.json                             # Mule min version (4.13.0) & Java 17 declaration
├── .gitignore                                     # Git exclusion rules
├── README.md                                      # Project documentation
├── sample.py                                      # Synthetic test data generator (APP-1001..APP-1010)
├── sample-checklist.json                          # Root copy of product checklist rules
├── sample-manifest.json                           # Root copy of sample manifests
├── sample-data-README.txt                         # Summary of generated test scenarios
│
├── sample-documents/                              # Staging source folders read by Mule File Connector
│   ├── APP-1001/                                  # All required documents valid
│   ├── APP-1002/                                  # Missing ADDRESS_PROOF
│   ├── APP-1003/                                  # Unsupported .exe file
│   ├── APP-1004/                                  # Oversized payslip (> 5 MB)
│   ├── APP-1005/                                  # Zero-byte bank statement
│   ├── APP-1006/                                  # Spoofed .pdf (invalid signature)
│   ├── APP-1007/                                  # Valid documents (source-only test)
│   ├── APP-1008/                                  # Duplicate SHA-256 payslip content
│   ├── APP-1009/                                  # 7 payslips (exceeds max of 6)
│   └── APP-1010/                                  # Multiple failures (0-byte + invalid signature + missing)
│
└── src/
    ├── main/
    │   ├── mule/
    │   │   └── document-verification.xml          # Global configs, HTTP listeners, subflows, File ops
    │   └── resources/
    │       ├── application.properties             # Runtime properties (port, storage dirs)
    │       ├── application.properties.example     # Safe template properties file
    │       ├── log4j2.xml                         # Runtime logging config
    │       ├── sample-checklist.json              # Product checklist loaded at runtime
    │       ├── sample-manifest.json               # Fallback manifest loaded at runtime
    │       ├── dwl/
    │       │   └── evaluate.dwl                   # Core DataWeave 2.0 validation script
    │       └── api/                               # RAML 1.0 API specification & schemas
    │           ├── document-verification-api.raml
    │           ├── datatypes/
    │           │   ├── error-response.raml
    │           │   ├── verification-request.raml
    │           │   └── verification-response.raml
    │           └── examples/
    │               ├── error-response-400.json
    │               ├── verify-request-app1001.json
    │               ├── verify-response-incomplete.json
    │               └── verify-response-success.json
    └── test/
        ├── munit/
        │   ├── document-verification-test-suite.xml   # 9 functional MUnit tests
        │   ├── health-test-suite.xml                  # 2 health MUnit tests
        │   └── request-validation-test-suite.xml      # 4 request validation MUnit tests
        └── resources/
            └── log4j2-test.xml                        # Test logging configuration
```

---

## 8. Prerequisites

- **Java Development Kit (JDK):** Java `17` (required by `mule-artifact.json`).
- **MuleSoft Anypoint Studio:** `7.29.x` or compatible with **Mule Runtime `4.13.0 EE`** (for local Studio run/debug).
- **Apache Maven:** `3.9.x` (standalone or Anypoint Studio's embedded Maven distribution).
- **Python:** `3.8+` (optional; only needed to regenerate synthetic test fixtures via `sample.py`).
- **Database / Message Broker / SMTP:** **None required.** This standalone module does not connect to any database, ActiveMQ broker, or SMTP server.

---

## 9. Installation and Configuration

### 1. Clone the Repository

```bash
git clone <repository-url>
cd document-verification
```

### 2. Configure Runtime Properties

Review `src/main/resources/application.properties` (and reference `src/main/resources/application.properties.example`):

```properties
http.port=8082

storage.workingDir=<path-to-document-verification>
storage.sourceDir=sample-documents
storage.verifiedDir=data/loans/verified
storage.quarantineDir=data/loans/quarantine

verification.maxInspectBytes=52428800
```

- **Important:** `storage.workingDir` must resolve to the root directory of `document-verification` so the Mule File Connector can locate `sample-documents/` and write to `data/loans/`.
- When running in **Anypoint Studio**, set `storage.workingDir` to your local absolute project path (or pass `-Dstorage.workingDir=/your/path/document-verification` in Run Configuration VM arguments).
- No database initialization scripts, ActiveMQ brokers, or SMTP credentials are required.

### 3. Generate or Reset Sample Documents

Because live `POST /verify` executions physically **move** files from `sample-documents/{applicationId}` into `data/loans/verified/` or `data/loans/quarantine/`, reset the test fixtures before running tests:

```bash
python sample.py
```

### 4. Build and Run MUnit Tests via Maven

Ensure `JAVA_HOME` points to JDK 17, then run:

```bash
mvn clean test
```

### 5. Run Locally in Anypoint Studio

1. Open **Anypoint Studio** and import the project via **File > Import > Anypoint Studio > Packaged mule application / Existing Maven Projects**.
2. Verify `storage.workingDir` in `src/main/resources/application.properties` matches your local project root.
3. Right-click `document-verification` > **Run As > Mule Application**.
4. Wait for the console log to show the application status as `DEPLOYED` on port `8082`.

---

## 10. API Documentation

Base URL (local): `http://localhost:8082`
Formal API specification: [src/main/resources/api/document-verification-api.raml](src/main/resources/api/document-verification-api.raml)

### Endpoints Summary

| Method | Path | Description | Status Codes |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Returns service health status | `200` |
| `POST` | `/verify` | Inspects, validates, and routes application documents | `200`, `400`, `404`, `500` |

### `GET /health`

```bash
curl -s http://localhost:8082/health
```

**Response (`200 OK`):**

```json
{
  "status": "UP",
  "service": "document-verification"
}
```

### `POST /verify`

**Request Headers:**

- `Content-Type: application/json`

**Minimal Request Example (uses `sample-manifest.json` fallback):**

```bash
curl -X POST http://localhost:8082/verify \
  -H "Content-Type: application/json" \
  -d '{
    "applicationId": "APP-1001",
    "productCode": "HOME-LOAN-STD"
  }'
```

**Full Request Example:**

```json
{
  "applicationId": "APP-1001",
  "requestId": "REQ-1001-001",
  "product": {
    "productCode": "HOME-LOAN-STD",
    "requestedAmount": 3500000,
    "currency": "INR",
    "tenureMonths": 180
  },
  "applicant": {
    "firstName": "Sample1",
    "lastName": "Applicant",
    "email": "app-1001@example.com",
    "employmentType": "SALARIED"
  },
  "documentManifest": {
    "stagingFolder": "sample-documents/APP-1001",
    "documentCount": 5,
    "documents": [
      { "docType": "IDENTITY_PROOF", "fileName": "identity.pdf" },
      { "docType": "ADDRESS_PROOF", "fileName": "address.pdf" },
      { "docType": "PAYSLIP", "fileName": "payslip1.pdf" },
      { "docType": "PAYSLIP", "fileName": "payslip2.pdf" },
      { "docType": "BANK_STATEMENT", "fileName": "bank_statement.pdf" }
    ]
  }
}
```

*(Note: Individual manifest items also support an optional `sha256` or `checksum` field for integrity verification.)*

**Success Response (`200 OK` — `DOCUMENTS_VERIFIED`):**

```json
{
  "applicationId": "APP-1001",
  "overallVerificationPassed": true,
  "verificationStatus": "DOCUMENTS_VERIFIED",
  "verifiedDocuments": [
    { "documentType": "ADDRESS_PROOF", "fileName": "address.pdf" },
    { "documentType": "BANK_STATEMENT", "fileName": "bank_statement.pdf" },
    { "documentType": "IDENTITY_PROOF", "fileName": "identity.pdf" },
    { "documentType": "PAYSLIP", "fileName": "payslip1.pdf" },
    { "documentType": "PAYSLIP", "fileName": "payslip2.pdf" }
  ],
  "missingDocuments": [],
  "invalidDocuments": [],
  "reasonCodes": [],
  "message": "All required documents have been verified successfully."
}
```

**Business Incomplete Response (`200 OK` — `DOCUMENTS_INCOMPLETE`, e.g., `APP-1002`):**

```json
{
  "applicationId": "APP-1002",
  "overallVerificationPassed": false,
  "verificationStatus": "DOCUMENTS_INCOMPLETE",
  "verifiedDocuments": [
    { "documentType": "BANK_STATEMENT", "fileName": "bank_statement.pdf" },
    { "documentType": "IDENTITY_PROOF", "fileName": "identity.pdf" },
    { "documentType": "PAYSLIP", "fileName": "payslip1.pdf" },
    { "documentType": "PAYSLIP", "fileName": "payslip2.pdf" }
  ],
  "missingDocuments": ["ADDRESS_PROOF"],
  "invalidDocuments": [],
  "reasonCodes": ["MISSING_REQUIRED_DOCUMENT"],
  "message": "Some required documents are missing or invalid."
}
```

**Validation Error (`400 Bad Request` — Missing/Empty `applicationId`):**

```json
{
  "status": "ERROR",
  "errorCode": "INVALID_REQUEST",
  "message": "applicationId is required"
}
```

**Folder Not Found (`404 Not Found` — e.g., `APP-9999`):**

```json
{
  "applicationId": "APP-9999",
  "overallVerificationPassed": false,
  "verificationStatus": "DOCUMENTS_INCOMPLETE",
  "verifiedDocuments": [],
  "missingDocuments": ["IDENTITY_PROOF", "ADDRESS_PROOF", "PAYSLIP", "BANK_STATEMENT"],
  "invalidDocuments": [],
  "reasonCodes": ["FOLDER_NOT_FOUND", "MISSING_REQUIRED_DOCUMENT"],
  "message": "The staging folder for this application was not found."
}
```

---

## 11. Database Design

**Not applicable in this standalone module.**

This service does not connect to any relational or NoSQL database. Instead:
- Product checklist rules are stored in [src/main/resources/sample-checklist.json](src/main/resources/sample-checklist.json).
- Fallback test manifests are stored in [src/main/resources/sample-manifest.json](src/main/resources/sample-manifest.json).
- Document custody state is represented on the local filesystem under `sample-documents/{applicationId}`, `data/loans/verified/{applicationId}`, and `data/loans/quarantine/{applicationId}`.

In a production multi-module deployment, verification outcomes, SHA-256 digests, and quarantine reason codes would be persisted to an audit table in a shared database.

---

## 12. Security and Error Handling

### Input Validation and Path Safety

- **Mandatory `applicationId`:** Validated via a `<choice>` router before any file I/O; empty or missing values immediately return `400 INVALID_REQUEST`.
- **Client Path Override Prevention:** Any `documentManifest.stagingFolder` value supplied by the caller is ignored; the source path is constructed from `storage.sourceDir` + `applicationId`. *(See Known Limitations regarding strict `applicationId` regex validation.)*

### Scoped Error Handling Strategy

- **Missing Folder (`FILE:ILLEGAL_PATH`):** Handled in `inspect-files-flow` via `<try>` + `<on-error-continue>`, preserving a structured `404` `VerificationResponse` with `FOLDER_NOT_FOUND`.
- **Unreadable Files:** Handled in `inspect-files-flow` via `<try>` + `<on-error-continue>`, flagging only the affected file as `UNREADABLE` so remaining documents continue processing.
- **File Move Failures:** Handled in `move-files-flow` via `<try>` + `<on-error-propagate>`, logging an `ERROR` and aborting with HTTP `500` so partial silent failures do not go unnoticed.
- **Global Error Handler:** Not currently defined; unhandled runtime exceptions (such as malformed JSON payloads) use Mule's default `500` error handler.

### Duplicate Prevention and Data Protection

- **Content Deduplication:** SHA-256 digests catch identical files uploaded under different filenames (`DUPLICATE_DOCUMENT`).
- **Sensitive Data Hygiene:** All test fixtures generated by `sample.py` use synthetic PDFs and placeholder identities (`Sample1 Applicant`, `app-1001@example.com`). No real customer PII, passwords, API keys, or secrets exist in the repository.
- **Retries / DLQ / TLS:** Not implemented in this synchronous local module.

---

## 13. Testing and Validation

### Automated MUnit Test Suites

The project includes **15 MUnit tests** across 3 suites under [src/test/munit/](src/test/munit/):

- **[health-test-suite.xml](src/test/munit/health-test-suite.xml) (2 tests):** Validates `GET /health` payload and `UP` status.
- **[request-validation-test-suite.xml](src/test/munit/request-validation-test-suite.xml) (4 tests):** Validates `400` on missing/empty `applicationId`, `200` on `APP-1001`, and `404` (`FOLDER_NOT_FOUND`) on `APP-9999`.
- **[document-verification-test-suite.xml](src/test/munit/document-verification-test-suite.xml) (9 tests):** Tests `APP-1001` through `APP-1008` and `APP-1010` while mocking `file:move` and `file:copy` in `<munit:before-test>` to protect sample fixtures.

### Sample Test Scenarios (`APP-1001` – `APP-1010`)

| Application ID | Scenario Covered | Expected Outcome |
| :--- | :--- | :--- |
| `APP-1001` | All 5 required `HOME-LOAN-STD` documents valid | `200` / `DOCUMENTS_VERIFIED` |
| `APP-1002` | Missing mandatory `ADDRESS_PROOF` | `200` / `DOCUMENTS_INCOMPLETE` (`MISSING_REQUIRED_DOCUMENT`) |
| `APP-1003` | Unsupported `.exe` file (`malicious.exe`) | `200` / `DOCUMENTS_INCOMPLETE` (`UNSUPPORTED_TYPE`) |
| `APP-1004` | Oversized `payslip1.pdf` (`> 5 MB`) | `200` / `DOCUMENTS_INCOMPLETE` (`FILE_TOO_LARGE`) |
| `APP-1005` | Zero-byte `bank_statement.pdf` | `200` / `DOCUMENTS_INCOMPLETE` (`ZERO_LENGTH`) |
| `APP-1006` | Text file renamed to `fake_payslip.pdf` | `200` / `DOCUMENTS_INCOMPLETE` (`INVALID_SIGNATURE`) |
| `APP-1007` | Valid source folder check (`sample-documents/APP-1007`) | `200` / `DOCUMENTS_VERIFIED` |
| `APP-1008` | Duplicate content (`payslip2.pdf` == `payslip1.pdf` SHA-256) | `200` / `DOCUMENTS_INCOMPLETE` (`DUPLICATE_DOCUMENT`) |
| `APP-1009` | 7 payslips uploaded (product max is 6) | `200` / `DOCUMENTS_INCOMPLETE` (`MAX_DOCUMENTS_EXCEEDED`) *(sample fixture only; no MUnit test yet)* |
| `APP-1010` | Multiple failures (`ZERO_LENGTH` + `INVALID_SIGNATURE` + missing) | `200` / `DOCUMENTS_INCOMPLETE` |

### Verified Execution Results

Executed against Mule Runtime `4.13.0` (`munit-maven-plugin:3.7.5`, Java `17.0.20`) after regenerating fixtures with `python sample.py`:

| Test Suite | Tests | Passed | Failed | Errors | Skipped |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `health-test-suite.xml` | 2 | 2 | 0 | 0 | 0 |
| `request-validation-test-suite.xml` | 4 | 4 | 0 | 0 | 0 |
| `document-verification-test-suite.xml` | 9 | 2 | 7 | 0 | 0 |
| **Total** | **15** | **8** | **7** | **0** | **0** |

- **MUnit Application Coverage:** `90.70%` (`Resources: 1`, `Flows: 7`, `Processors: 43`).
- **Passing Tests (`8`):** Both `health-test-suite.xml` tests, all 4 `request-validation-test-suite.xml` tests (`400`, `200`, `404`), plus `app-1001-all-valid-documents-test` and `app-1007-valid-documents-test`.
- **Failing Tests (`7`):** `app-1002`, `app-1003`, `app-1004`, `app-1005`, `app-1006`, `app-1008`, and `app-1010` all fail on the `verificationStatus == "DOCUMENTS_INCOMPLETE"` assertion (receiving `"DOCUMENTS_VERIFIED"` instead), even though `overallVerificationPassed` evaluates to `false` and invalid files are routed to quarantine.
- **Root Cause Identified:** In [evaluate.dwl](src/main/resources/dwl/evaluate.dwl#L274), `var allGood = folderFound and not isEmpty(rules) and isEmpty(missingTypes) and isEmpty(invalidDocuments)` is parsed in DataWeave 2.0 as `folderFound and not (isEmpty(rules) and isEmpty(missingTypes) and isEmpty(invalidDocuments))`. Because `rules` is non-empty, `isEmpty(rules)` is `false`, making `not (false and ...)` evaluate to `true` whenever `folderFound` is `true` (whereas `overallPassed` on line 268 uses the precomputed `hasRules` variable and evaluates correctly). Fixing this requires parenthesizing `(not isEmpty(rules))` or reusing `hasRules` in `allGood`.

---

## 14. Deployment

### Local Packaging and Execution

Build a deployable Mule application JAR without running tests:

```bash
mvn clean package -DskipTests
```

This produces `target/document-verification-1.0.0-SNAPSHOT-mule-application.jar`, which can be deployed to a standalone Mule 4.13.0 runtime (`$MULE_HOME/apps/`) or run directly inside Anypoint Studio.

### CloudHub Considerations

While the application packages as a standard Mule 4 artifact, **direct CloudHub deployment is not recommended without refactoring storage**:
- CloudHub workers use ephemeral local filesystems and do not share local disk across workers or restarts.
- Before deploying to CloudHub, replace local `File_Config` operations with shared object storage (Amazon S3, Azure Blob Storage, or Google Cloud Storage) and bind the HTTP listener to `${http.port}` (CloudHub `8081` / HTTPS `8082`).

---

## 15. Known Limitations and Future Enhancements

### Current Limitations

1. **DataWeave `not` Precedence Bug in `verificationStatus` (`evaluate.dwl:274`):** `allGood` omits parentheses around `not isEmpty(rules)`, causing `verificationStatus` to return `"DOCUMENTS_VERIFIED"` whenever `folderFound` is `true` and `rules` is non-empty (causing 7 of 9 functional MUnit tests to fail), even though `overallVerificationPassed` correctly returns `false`.
2. **Hardcoded Local `workingDir` Path (`application.properties:4`):** `storage.workingDir` is set to a local Windows workspace path, which requires updating for other developer environments (see `application.properties.example`).
3. **Destructive File Move (`file:move`):** Moving files out of `sample-documents/{applicationId}` makes `POST /verify` non-idempotent—re-running the same `applicationId` immediately afterward sees an empty folder unless files are restored via `python sample.py`.
4. **RAML Without APIkit:** [document-verification-api.raml](src/main/resources/api/document-verification-api.raml) documents the contract, but `mule-apikit-module` is not wired into `document-verification.xml`, so strict schema validation and APIkit global error mapping are absent.
5. **Unused Size Guard Property:** `verification.maxInspectBytes` is defined in `application.properties` (`52428800`) but not enforced before `file:read`.
6. **Full-File Hex Conversion in Memory:** `inspect-files-flow` converts the entire file binary to hex (`toHex(rawBytes)`) rather than slicing only the first header bytes for signature checking.
7. **Missing `APP-1009` MUnit Test:** `MAX_DOCUMENTS_EXCEEDED` is implemented in `evaluate.dwl` and `sample.py`, but lacks an MUnit test case in `document-verification-test-suite.xml`.
8. **Path Validation & Security:** `applicationId` is not sanitized with an allowlist regex before path concatenation, and HTTP transport lacks TLS and authentication policies.
9. **No Resubmission Workflow, DB, or JMS Integration:** As a standalone module, resubmission versioning, audit persistence, and JMS queues (`loan.verification.queue`, `loan.scoring.queue`, `loan.decision.queue`) are not implemented.

### Planned Future Enhancements

- Enforce `^[A-Za-z0-9-]+$` validation on `applicationId` and add a global `<error-handler>` returning consistent RAML `ErrorResponse` JSON on `500` errors.
- Slice only the first 16 bytes for magic-byte detection and enforce `verification.maxInspectBytes` before reading files into memory.
- Wire APIkit Router to enforce `document-verification-api.raml` schemas automatically.
- Migrate file storage from local File Connector to AWS S3 / Cloud Storage for stateless CloudHub deployment.
- Add Anypoint MQ / ActiveMQ integration (`loan.verification.queue`, `loan.scoring.queue`, `loan.decision.queue`) and database audit logging for end-to-end loan processing.

---

## 16. Contributors

- **Document Verification Module (Member 2):** Developed for the Cognizant NPN MuleSoft Hackathon — Banking Loan Application Processing track.
- **Repository History Note:** This project folder does not yet have an initialized Git commit history (`.git` directory is not present), and no `AUTHORS` file is included in the repository.

---

## 17. License

No `LICENSE` file is currently included in this repository. All rights remain with the repository author unless a license is explicitly added.
