# Evaluation Plan — Mixed File Dump to Source-Traced Knowledge Base

> Blueprint: file_dump_knowledge_base_v1, version 1.0, SHA-256 ef9ba43c10fefcc66982e6ea12393ac8e599d70512330a92db79a559543b046b

> How the quality of this solution is measured. Generated from the blueprint.

## Goal
Demonstrate: Show on a made-up test dump (nested zip, text PDF, scanned PDF, PNG, JSON, GeoTIFF, plus a corrupted file, a duplicate, a mis-named file, a safe zip-bomb test and a prompt-injection file) that every file lands in the right bucket (approved, arguable, trash) with source-traced facts.

Success criteria:
- time saved per dump
- ease of use
- simple and understandable use case
- fast sorting
- every fact and routing reason shown with a source quote

## Stated evaluation requirements
Judged on a made-up test dump. A fact is trusted only if its quote passes the curator's check; model confidence is a self-rating only. Everything else (low-quality scans, unverified facts, injection attempts) goes to the arguable bucket for human review. Pass = each test file ends up in the right bucket (approved, arguable, trash).

Metrics: bucket correctness per file on a test dump, quote-check pass rate (facts kept versus dropped), number of dropped facts, share of scans correctly sent to arguable, and whether every injection or blocked-archive test ends in the expected bucket.

## Recommended metrics
- **Output type:** structured_json, report, markdown (schema: `KnowledgeBase`)
- For structured extraction, use the GAIK `extraction_eval` framework (field-level Precision / Recall / F1, hallucination rate) via `ExtractionEvaluator`.
- For RAG / answers, use `RAG_eval` (faithfulness, answer relevance, context precision/recall) via `RAGEvaluator`.
- For transcription, use `transcription_eval`; for translation, `translation_eval`; for report writing, `report_writing_eval`.

Custom expected-bucket check against the test dump (`poc/evals/run_basic_eval.py` is the generic starting point); the curator's own verbatim-quote check supplies the evidence measure.

## Test data
- **Data sources:** user-supplied dump of files and archives
- Place ground-truth examples under `evals/ground_truth/` and predictions under `evals/predictions/`.

Test data: the built-in invented dump (14 files with archives, a duplicate, a corrupted file, a mis-named zip, a zip bomb, a traversal zip and an injection memo) plus 8 invented single files. Ground truth is the expected bucket per file, written by hand. Real, anonymised dumps still need to be added.

## Thresholds and acceptance
- Every fact has a file name and a page, sheet or row locator
- A fact whose quote fails the check is dropped and listed under knowledge.dropped
- Model confidence is not evidence; only found_in_text and the quote check count

Pass: every file in the test dump ends in its expected bucket; zero unverified facts reach approved; every blocked or injected file is reported; every scan is arguable unless confirmed. Thresholds for real data are to be set after the first real dump.

## Human review
- **Required:** yes
- **Reviewers:** customer_service_staff, team_leads

## Limitations
Small invented sample only; scan reading and low resolution are not tested on real scans; curator output varies between runs, so a single run is not a stable measure; text and JSON facts have no page locator.
