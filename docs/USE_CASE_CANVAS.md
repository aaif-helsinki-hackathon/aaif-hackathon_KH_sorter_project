# Use-case specification / GenAI Product Canvas

## Project

**Mixed File Dump to Source-Traced Knowledge Base**

**Team:** KH

## Users

Customer-service staff who need to sort mixed document dumps. Team leads or service staff
review the proposed category and responsible team before taking action.

## Current problem

Staff receive a mix of files and nested archives that must be opened, identified, sorted,
and forwarded manually. Unusual file types, scans, duplicates, and misleading filenames
make the work slow and error-prone. It can also be difficult to explain why a file or fact
was assigned to a category or team.

## Expected benefit

Reduce manual opening and sorting, make routing proposals easier to verify, and keep
source evidence alongside extracted facts. Useful future measures include time per dump,
per-file bucket accuracy, and the share of proposed routes supported by a verifiable
source quote. These benefits have not yet been measured.

## Inputs

- **CLI PoC:** A user-provided folder or files, including supported PDFs, DOCX/XLSX,
  CSV, TXT/Markdown, PNG/JPEG/WEBP, JSON/GeoJSON/GeoTIFF, `.eml`, and ZIP/TAR archives
  (nested archives are supported; 7z requires the optional package).
- **Streamlit app:** The built-in synthetic fixture or password-protected sample uploads.
  Uploads run on the Streamlit host; AI processing is opt-in.
- **Configuration:** `poc/config.yaml`, extraction prompt and output schema. AI-enabled
  runs need provider credentials in `poc/.env` or Streamlit Secrets; never commit credentials.

## Process

1. Intake stages files, hashes them, skips exact duplicates, and applies archive size,
   count, depth, compression-ratio, path, and link limits. Input files are not executed.
2. Content-based identification routes supported text documents, scans/images, local
   structured/geospatial data, and email to the appropriate handler. Unsupported or
   unreadable files receive a reason.
3. In AI-enabled CLI mode, GAIK components normalize documents, extract scan content,
   classify documents, trace source quotes, judge scans where supported, and curate facts.
   Local-only mode skips external model calls.
4. Instruction-like text is flagged before later model stages; flagged files are excluded
   from subsequent classifier, scan-judge, and curation calls. Images must first be sent
   to VisionExtractor before their extracted text can be screened. Sensitive-data quotes
   are withheld. Files are bucketed as evidence-supported (still requiring human review),
   arguable, or trash.
5. The CLI writes routing proposals to a JSON review queue. The Streamlit app supports
   approve, edit, and reject actions for the current session, and provides downloads for
   the reviewed queue, review log, report, and sorted-file ZIP.

## Outputs

CLI runs create a sorted file tree, `sorted_index.json`, topic knowledge JSON files,
`processing_report.md`, `review_queue.json`, and an intake manifest under `poc/output/`.
The Streamlit app can export the sorted tree as a ZIP (up to 100 MiB uncompressed).
Review edits and their log exist only in the current session; there is no durable reviewer
identity or persistence.

## Adoption

Run locally with Python 3.11+ and dependencies from `poc/requirements.txt`. Start the
Streamlit app with `streamlit run poc/app.py`; in Streamlit Community Cloud, select
`poc/app.py` as the entry point and Python 3.11. The synthetic demo needs no secrets.
Sample uploads require a shared `UPLOAD_PASSWORD`; five failed attempts trigger a
best-effort 15-minute in-memory lockout per IP/session. AI processing is off by default
and requires credentials for the configured provider. The shared-password gate and
throttle are not production authentication.

## Risks and mitigations

| Risk | Mitigation and status |
|---|---|
| Archive bombs, path traversal, links, or executable content | Intake limits, path/link checks, and byte-only handling are implemented. |
| Prompt-injection text in documents | Extracted instruction-like text is screened before subsequent model stages and excluded from later calls; the first vision extraction must still receive the image, and detection is not a guarantee against every attack. |
| Incorrect or unsupported extraction | Quotes and source evidence are checked where supported; uncertain files go to `arguable`. Human review is expected, but durable approval is not implemented in the Cloud demo. |
| Personal or confidential data | Streamlit uploads are processed on the hosted server; temporary working files are removed after the run, but upload bytes may remain in the browser session. AI is off by default; enabling it may send content to configured providers. The shared-password gate is not production authentication. Do not use sensitive customer data until privacy, access, retention, and provider controls are approved. |
| Incomplete coverage or evaluation | Audio/video, NetCDF/HDF5, and some legacy formats are unsupported; real scans have not been tested. The automated evaluation covers the built-in synthetic local-only baseline, not model extraction quality or quote accuracy. |
