# User Guide — Mixed File Dump to Source-Traced Knowledge Base

> Blueprint: file_dump_knowledge_base_v1, version 1.0, SHA-256 ef9ba43c10fefcc66982e6ea12393ac8e599d70512330a92db79a559543b046b

> How to run the solution, provide input, inspect output, and adjust settings.

## What this does
The CLI PoC accepts mixed files, folders and nested archives, then writes source-traced
outputs and routing proposals to local files. The Streamlit Community Cloud demo is
available for the built-in synthetic fixture and password-protected sample uploads. It
supports session-only review decisions and downloads for the queue, review log, report,
and sorted-file ZIP.

Files are automatically bucketed as evidence-supported (still requiring human review),
arguable, or trash. Local-only mode puts retained files in arguable.

## Prerequisites
- Python 3.11+
- Install dependencies: `pip install -r poc/requirements.txt`
- For Streamlit uploads, set a strong `UPLOAD_PASSWORD` in `poc/.env` locally or in
  Streamlit Community Cloud app Secrets.
- AI processing is off by default. To enable it, configure the provider credentials used
  by `poc/config.yaml` in `poc/.env` or Streamlit Secrets.
- Optional local integrations are listed in `poc/requirements-optional.txt`.

## Providing input
- **Expected input:** archive, pdf, docx, xlsx, csv, text, image, json, geospatial, email, audio (formats: zip, 7z, tar, pdf, docx, xlsx, csv, txt, md, png, jpg, webp, json, geojson, tif, nc, h5, eml, msg)
- **CLI:** Place your input file(s) in `poc/sample_input/`.
- **Streamlit:** Unlock **Test with your own files** with the configured shared password and
  upload up to 20 files (25 MB each, 50 MB total). ZIP/TAR archives are supported.

Put any files, folders or archives (zip, tar, 7z, nested) in the `sample_input` folder; there are no file name requirements. Audio, video, legacy Word/Excel and HEIC files are not processed and go to trash with a reason.

## Running

### Streamlit app

Deploy `poc/app.py` from the new GitHub repository. See `poc/README.md` for deployment
steps. **Run synthetic demo** processes invented sample files. To test your own data,
unlock **Test with your own files** and upload files. Processing is local-only by default;
the optional AI setting may send relevant content to configured providers.

### CLI

```bash
python poc/run_poc.py --local-only --synthetic
```

For AI-enabled CLI runs, configure a provider in `poc/config.yaml` and its credentials in
`poc/.env`; those runs may send document content to that provider. Extracted instruction-
like text is screened before later model stages. Images must first be processed by
VisionExtractor before their extracted text can be screened.

## Inspecting the output
- CLI results are written to `poc/output/`. Streamlit results are held in the current browser session and are not persisted.
- The output is structured_json, report, markdown following the `KnowledgeBase` schema.
- In the Streamlit app, edit category/team fields or choose approve, edit, or reject in
  the routing table, then save. Decisions and the audit log remain only in the current
  session; download them before closing or clearing the session.
- The sorted file tree can be downloaded as a ZIP (up to 100 MiB uncompressed).
- The shared-password gate rate-limits five failed attempts for 15 minutes per client IP
  when available, otherwise per Streamlit session. This best-effort in-memory limit is
  not production authentication.

For CLI runs, start with `processing_report.md`, then `review_queue.json`. Check each
proposed team against its quote, and open scans and arguable files first.

To run the repeatable synthetic evaluation from `poc/`:

```bash
python run_poc.py --synthetic --local-only
python evals/run_basic_eval.py
```

It compares expected buckets and injection, duplicate, and blocked-entry outcomes for the
built-in fixture. It does not evaluate model extraction or quote accuracy.

## Adjusting settings
| To change... | Edit... |
|--------------|---------|
| What is extracted / the fields | `poc/prompts/extraction_requirements.md` then re-run (schema regenerates) |
| Output structure | `poc/schemas/output_schema.py` |
| Model / temperature | `poc/config.yaml` |

## Privacy note
Streamlit uploads are processed on the hosted server. Temporary working copies are removed
after a run, but Streamlit may retain uploaded bytes during the browser session. AI is off
by default; enabling it may send content to configured providers. The shared-password gate
is not production authentication. Do not upload sensitive customer data without approved
privacy, access-control, and retention arrangements. CLI outputs are unencrypted.
