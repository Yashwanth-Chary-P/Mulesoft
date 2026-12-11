
%dw 2.0
output application/java

// ==========================================================
// STEP 1: GET INPUT DATA FROM THE PREVIOUS MULE FLOW
// ==========================================================

// Rules: Document validation rules loaded from sample-checklist.json
var rules = vars.rules default {}

// Manifest: Expected documents for this loan application
var manifest = vars.manifest default []

// Inspected: Actual file details collected from the staging folder
var inspected = vars.inspected default []

// Indicates whether the application's staging folder exists
var folderFound = vars.folderFound default false

// Unique application ID
var applicationId = vars.applicationId default ""


// ==========================================================
// STEP 2: HELPER FUNCTIONS
// These functions are reusable pieces of logic.
// ==========================================================

// Extract file extension from filename.
// Example: "identity.PDF" returns "pdf".
fun extOf(name) = do {
    var parts = ((name default "") as String) splitBy "."
    ---
    if (sizeOf(parts) > 1) lower(parts[-1]) else ""
}

// Check the actual file signature (magic bytes).
// This helps verify that the file content matches its extension.
// PDF starts with 25504446.
// JPG/JPEG starts with FFD8FF.
fun hasSignature(ext, signature) =
    if (ext == "pdf")
        (upper(signature default "")) startsWith "25504446"
    else if (ext == "jpg" or ext == "jpeg")
        (upper(signature default "")) startsWith "FFD8FF"
    else
        false

// Add a rejection reason to a file's existing details.
// Example: Add reasonCode: "UNSUPPORTED_TYPE".
fun withReason(file, reason) = file ++ {reasonCode: reason}


// ==========================================================
// STEP 3: PHASE 1 - INDIVIDUAL FILE VALIDATION
// Every inspected file goes through these checks.
// ==========================================================

var phase1 = inspected map ((f) -> do {

    // Get the current file name.
    var fileName = f.fileName default ""

    // Find the matching file in the expected document manifest.
    var entry = (manifest filter ((m) -> (m.fileName default "") == fileName))[0] default null

    // Identify the document category (IDENTITY_PROOF, PAYSLIP, etc.).
    var docType = if (entry == null) null else (entry.docType default null)

    // Fetch validation rules for this document category.
    var rule = if (docType == null) null else (rules[docType] default null)

    // Extract the extension of the file.
    var ext = extOf(fileName)

    // Get expected SHA-256 checksum from the manifest, if provided.
    var expectedChecksum =
        if (entry == null) null
        else entry.sha256 default entry.checksum default null

    // Get the actual checksum calculated during file inspection.
    var actualChecksum = lower(f.sha256 default "")

    // Convert maximum permitted file size from MB to bytes.
    var maxBytes = if (rule == null) 0 else ((rule.maxSizeMB default 0) as Number) * 1048576

    // Check the file against validation conditions.
    // The first failed condition determines its rejection reason.
    var reason =
        if (!(f.readable default false))
            "UNREADABLE"

        // Reject empty files.
        else if ((f.sizeBytes default 0) == 0)
            "ZERO_LENGTH"

        // Reject files not registered in the manifest
        // or without a valid document type/rule.
        else if (entry == null or docType == null or rule == null)
            "MANIFEST_MISMATCH"

        // Check whether the extension is allowed.
        else if (not ((rule.extensions default []) contains ext))
            "UNSUPPORTED_TYPE"

        // Check whether actual file content matches its extension.
        else if (not hasSignature(ext, f.signature default ""))
            "INVALID_SIGNATURE"

        // Reject files exceeding the permitted size.
        else if ((f.sizeBytes default 0) > maxBytes)
            "FILE_TOO_LARGE"

        // Compare expected and actual SHA-256 checksums.
        else if (expectedChecksum != null and lower(expectedChecksum as String) != actualChecksum)
            "CHECKSUM_MISMATCH"

        // No validation failure.
        else
            null

    ---
    // Store the validation result for this file.
    {
        fileName: fileName,
        sourcePath: f.path default "",
        documentType: docType,
        sha256: actualChecksum,
        reasonCode: reason
    }
})


// ==========================================================
// STEP 4: PHASE 2 - DUPLICATE DOCUMENT DETECTION
// ==========================================================

// Compare each valid file's checksum with previously processed
// valid files. If the same checksum already exists, mark it
// as a duplicate document.
var phase2 = phase1 map ((item, idx) ->
    if (
        item.reasonCode == null and
        item.sha256 != "" and
        sizeOf(phase1 filter ((candidate, candidateIndex) ->
            candidateIndex < idx and candidate.reasonCode == null and candidate.sha256 == item.sha256
        )) > 0
    )
        withReason(item, "DUPLICATE_DOCUMENT")
    else
        item
)


// ==========================================================
// STEP 5: MAXIMUM DOCUMENT COUNT VALIDATION
// ==========================================================

// Check whether the number of documents of a particular type
// exceeds the maximum allowed count in the checklist.
var files = phase2 map ((item, idx) -> do {

    // Get rules for the current document type.
    var rule = if (item.documentType == null) {} else (rules[item.documentType] default {})

    // Maximum permitted documents for this category.
    var maxCount = rule.max default 0

    // Count previously accepted documents of the same type.
    var priorValidCount = sizeOf(phase2 filter ((candidate, candidateIndex) ->
        candidateIndex < idx and
        candidate.reasonCode == null and
        candidate.documentType == item.documentType
    ))

    ---
    // If maximum count is already reached, reject this file.
    if (item.reasonCode == null and priorValidCount >= maxCount)
        withReason(item, "MAX_DOCUMENTS_EXCEEDED")
    else
        item
})


// ==========================================================
// STEP 6: SEPARATE VALID DOCUMENTS
// ==========================================================

// Keep only documents that passed all individual validations.
var validFiles = files filter ((f) -> f.reasonCode == null)

// Group valid documents by their document type.
// Example: All PAYSLIPS will be grouped together.
var validByType = validFiles groupBy ((f) -> f.documentType)


// ==========================================================
// STEP 7: CHECK MISSING REQUIRED DOCUMENTS
// ==========================================================

// Compare the minimum required document count from the checklist
// against the actual number of valid documents available.
//
// Example:
// Required ADDRESS_PROOF = 1
// Available ADDRESS_PROOF = 0
// Result: ADDRESS_PROOF is missing.
var missingTypes =
    (rules pluck ((rule, typeKey) ->
        if ((rule.min default 0) > sizeOf(validByType[typeKey as String] default []))
            typeKey as String
        else
            null
    )) filter ((t) -> t != null)


// ==========================================================
// STEP 8: CREATE INVALID DOCUMENTS LIST
// ==========================================================

// Collect all rejected documents along with their rejection reasons.
var invalidDocuments = (files filter ((f) -> f.reasonCode != null)) map ((f) -> {
    fileName: f.fileName,
    reasonCode: f.reasonCode
})


// ==========================================================
// STEP 9: GENERATE OVERALL REASON CODES
// ==========================================================

// Collect all reasons why verification may have failed:
// 1. Staging folder does not exist.
// 2. Checklist rules are unavailable.
// 3. Required documents are missing.
// 4. Individual documents are invalid.
//
// distinctBy removes duplicate reason codes.
var reasonCodes =
    ((if (not folderFound) ["FOLDER_NOT_FOUND"] else [])
    ++ (if (isEmpty(rules)) ["CHECKLIST_NOT_FOUND"] else [])
    ++ (if (not isEmpty(missingTypes)) ["MISSING_REQUIRED_DOCUMENT"] else [])
    ++ (invalidDocuments map ((d) -> d.reasonCode))) distinctBy ((reason) -> reason)


// ==========================================================
// STEP 10: CALCULATE OVERALL VERIFICATION CONDITIONS
// ==========================================================

// Check whether checklist rules are available.
var hasRules = not isEmpty(rules)

// Check whether all mandatory documents are present.
var noMissing = isEmpty(missingTypes)

// Check whether there are no rejected documents.
var noInvalid = isEmpty(invalidDocuments)

// Check whether no failure reason codes exist.
var noReasons = isEmpty(reasonCodes)

// Check whether at least one valid document exists.
var hasValidFiles = sizeOf(validFiles) > 0

// Strict overall verification condition.
// Every condition must be true for overallVerificationPassed.
var overallPassed = folderFound and hasRules and noMissing and noInvalid and noReasons and hasValidFiles

// Existing business status calculation.
// Documents are considered verified if the folder exists,
// rules are available, and no required documents are missing
// or invalid.
var allGood = folderFound and not isEmpty(rules) and isEmpty(missingTypes) and isEmpty(invalidDocuments)


// ==========================================================
// STEP 11: GENERATE FINAL VERIFICATION RESPONSE
// ==========================================================

---
{
    // Application identification.
    applicationId: applicationId,

    // Strict overall verification result.
    overallVerificationPassed: overallPassed,

    // Existing verification status.
    verificationStatus: if (allGood) "DOCUMENTS_VERIFIED" else "DOCUMENTS_INCOMPLETE",

    // List of documents that passed validation.
    verifiedDocuments: validFiles map ((f) -> {
        documentType: f.documentType,
        fileName: f.fileName
    }),

    // List of mandatory document categories that are missing.
    missingDocuments: missingTypes,

    // List of rejected documents and their reasons.
    invalidDocuments: invalidDocuments,

    // All unique reasons for verification failure.
    reasonCodes: reasonCodes,

    // Human-readable verification result.
    message:
        if (allGood)
            "All required documents have been verified successfully."
        else if (not folderFound)
            "The staging folder for this application was not found."
        else
            "Some required documents are missing or invalid.",

    // Valid documents that should be moved to the verified folder.
    verifiedDocsToMove: validFiles map ((f) -> {
        fileName: f.fileName,
        sourcePath: f.sourcePath
    }),

    // Invalid documents that should be moved to quarantine.
    invalidDocsToMove: (files filter ((f) -> f.reasonCode != null)) map ((f) -> {
        fileName: f.fileName,
        sourcePath: f.sourcePath
    })
}
