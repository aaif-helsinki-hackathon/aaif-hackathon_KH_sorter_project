# User Guide — Mixed File Dump to Source-Traced Knowledge Base

> Blueprint: file_dump_knowledge_base_v1, version 1.0, SHA-256 ef9ba43c10fefcc66982e6ea12393ac8e599d70512330a92db79a559543b046b

> How to run the solution, provide input, inspect output, and adjust settings.

## What this does
The CLI PoC accepts mixed files, folders and nested archives, then writes source-traced
outputs and routing proposals to local files. The Streamlit Community Cloud demo is
available for the built-in synthetic fixture and password-protected sample uploads. It
displays the review queue read-only and does not record review decisions.

This proof of concept demonstrates: Show on a made-up test dump (nested zip, text PDF, scanned PDF, PNG, JSON, GeoTIFF, plus a corrupted file, a duplicate, a mis-named file, a safe zip-bomb test and a prompt-injection file) that every file lands in the right bucket (approved, arguable, trash) with source-traced facts.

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
`poc/.env`; those runs may send document content to that provider.

## Inspecting the output
- CLI results are written to `poc/output/`. Streamlit results are held in the current browser session and are not persisted.
- The output is structured_json, report, markdown following the `KnowledgeBase` schema.
- The Cloud demo's review queue is read-only. Durable human review is not implemented.

For CLI runs, start with `processing_report.md`, then `review_queue.json`. Check each
proposed team against its quote, and open scans and arguable files first.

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
