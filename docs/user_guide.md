# User Guide — Mixed File Dump to Source-Traced Knowledge Base

> Blueprint: file_dump_knowledge_base_v1, version 1.0, SHA-256 ef9ba43c10fefcc66982e6ea12393ac8e599d70512330a92db79a559543b046b

> How to run the solution, provide input, inspect output, and adjust settings.

## What this does
The CLI PoC accepts mixed files, folders and nested archives, then writes source-traced
outputs and routing proposals to local files. The Streamlit Community Cloud demo is
synthetic-data-only: it runs the built-in fixture and displays the review queue read-only.
It does not accept uploads or record review decisions.

This proof of concept demonstrates: Show on a made-up test dump (nested zip, text PDF, scanned PDF, PNG, JSON, GeoTIFF, plus a corrupted file, a duplicate, a mis-named file, a safe zip-bomb test and a prompt-injection file) that every file lands in the right bucket (approved, arguable, trash) with source-traced facts.

## Prerequisites
- Python 3.11+
- Install dependencies: `pip install -r poc/requirements.txt`
- For AI-enabled CLI runs only, copy `poc/.env.example` to `poc/.env` and fill in credentials for the providers in `poc/config.yaml`.
- The Streamlit demo requires no credentials. Optional local integrations are listed in `poc/requirements-optional.txt`.

## Providing input
- **Expected input:** archive, pdf, docx, xlsx, csv, text, image, json, geospatial, email, audio (formats: zip, 7z, tar, pdf, docx, xlsx, csv, txt, md, png, jpg, webp, json, geojson, tif, nc, h5, eml, msg)
- Place your input file(s) in `poc/sample_input/`.

Put any files, folders or archives (zip, tar, 7z, nested) in the `sample_input` folder; there are no file name requirements. Audio, video, legacy Word/Excel and HEIC files are not processed and go to trash with a reason.

## Running

### Streamlit Community Cloud demo

Deploy `poc/app.py` from the new GitHub repository. See `poc/README.md` for deployment
steps. Click **Run synthetic demo** to process invented sample files locally.

### CLI

```bash
python poc/run_poc.py --local-only --synthetic
```

For AI-enabled CLI runs, configure a provider in `poc/config.yaml` and its credentials in
`poc/.env`; those runs may send document content to that provider.

## Inspecting the output
- CLI results are written to `poc/output/`. Cloud demo results are held in the current browser session and are not persisted.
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
The Cloud demo uses invented data only and stores no results beyond the current session.
The CLI can process personal data; AI-enabled runs may send content to the configured
provider, and CLI outputs are unencrypted. Do not use real customer data without approved
privacy, access-control, and retention arrangements.
