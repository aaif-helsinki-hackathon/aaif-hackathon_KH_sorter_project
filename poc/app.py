from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path

import streamlit as st
from dotenv import dotenv_values
from streamlit.errors import StreamlitSecretNotFoundError

import outputs
from upload_security import PasswordAttemptLimiter

PROJECT_DIR = Path(__file__).resolve().parent
MAX_UPLOAD_FILES = 20
MAX_UPLOAD_FILE_MB = 25
MAX_TOTAL_UPLOAD_BYTES = 50 * 1024**2
UPLOAD_TIMEOUT_SECONDS = 300
MAX_PASSWORD_FAILURES = 5
PASSWORD_FAILURE_WINDOW_SECONDS = 15 * 60

_PASSWORD_LIMITER = PasswordAttemptLimiter(
    MAX_PASSWORD_FAILURES, PASSWORD_FAILURE_WINDOW_SECONDS
)

PROVIDER_ENV_VARS = (
    "AZURE_API_KEY",
    "AZURE_ENDPOINT",
    "AZURE_API_VERSION",
    "AZURE_DEPLOYMENT",
    "AZURE_TRANSCRIPTION_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "OPENAI_BASE_URL",
    "OPENAI_API_BASE",
    "EMBEDDING_MODEL",
    "AITTA_API_KEY",
    "AITTA_API_TOKEN",
    "AITTA_TOKEN",
    "AITTA_MODEL",
    "AITTA_BASE_URL",
    "AITTA_EMBEDDING_MODEL",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_PROJECT_ID",
    "GOOGLE_CLOUD_LOCATION",
    "GOOGLE_CLOUD_LOCATION_FALLBACK",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_FOUNDRY_API_KEY",
    "ANTHROPIC_FOUNDRY_RESOURCE",
    "LITELLM_MODEL",
    "LITELLM_API_KEY",
    "LITELLM_BASE_URL",
    "LITELLM_API_VERSION",
    "LITELLM_EMBEDDING_MODEL",
    "LOCAL_TRANSCRIBER_API_BASE",
    "LOCAL_TRANSCRIBER_API_KEY",
    "DOCLING_API_BASE",
    "DOCLING_API_PASSWORD",
    "GAIK_ALLOWED_ENDPOINT_HOSTS",
)
CREDENTIAL_ENV_VARS = {
    "AZURE_API_KEY",
    "OPENAI_API_KEY",
    "AITTA_API_KEY",
    "AITTA_API_TOKEN",
    "AITTA_TOKEN",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_FOUNDRY_API_KEY",
    "LITELLM_API_KEY",
    "LOCAL_TRANSCRIBER_API_KEY",
    "DOCLING_API_PASSWORD",
}


def _copy_project(work_dir: Path) -> None:
    shutil.copytree(
        PROJECT_DIR,
        work_dir,
        ignore=shutil.ignore_patterns(
            ".env", ".git", ".streamlit", ".venv", "__pycache__", "output", "sample_input"
        ),
    )


def _streamlit_secret(name: str):
    try:
        return st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None


def _local_settings() -> dict:
    env_file = PROJECT_DIR / ".env"
    return dotenv_values(env_file) if env_file.exists() else {}


def _configured_setting(name: str):
    value = os.environ.get(name) or _local_settings().get(name)
    secret_value = _streamlit_secret(name)
    if secret_value not in (None, ""):
        value = secret_value
    return value


def _runtime_env(allow_ai: bool) -> dict[str, str]:
    env = os.environ.copy()
    for name in PROVIDER_ENV_VARS:
        env.pop(name, None)
    env.pop("WIZARD_RUN_ID", None)
    env.pop("LOCAL_ONLY", None)

    if not allow_ai:
        env["LOCAL_ONLY"] = "1"
        return env

    local_values = _local_settings()
    for name in PROVIDER_ENV_VARS:
        value = local_values.get(name) or os.environ.get(name)
        secret_value = _streamlit_secret(name)
        if secret_value not in (None, ""):
            value = secret_value
        if name == "GOOGLE_SERVICE_ACCOUNT_JSON" and isinstance(value, dict):
            value = json.dumps(value)
        if isinstance(value, str) and value.strip():
            env[name] = value
    return env


def _password_attempt_key() -> str:
    try:
        remote_address = st.context.ip_address
    except (AttributeError, RuntimeError):
        remote_address = None
    if isinstance(remote_address, str) and remote_address.strip():
        address_hash = hashlib.sha256(remote_address.encode("utf-8")).hexdigest()
        return f"ip:{address_hash}"
    session_key = st.session_state.setdefault("upload_auth_session_key", uuid.uuid4().hex)
    return f"session:{session_key}"


def _load_results(work_dir: Path, mode: str) -> dict:
    output_dir = work_dir / "output"
    sorted_zip, sorted_zip_error = outputs.create_sorted_zip(output_dir)
    return {
        "index": json.loads((output_dir / "sorted_index.json").read_text(encoding="utf-8")),
        "queue": json.loads((output_dir / "review_queue.json").read_text(encoding="utf-8")),
        "report": (output_dir / "processing_report.md").read_text(encoding="utf-8"),
        "review_log": [],
        "review_revision": 0,
        "review_editor_id": uuid.uuid4().hex,
        "sorted_zip": sorted_zip,
        "sorted_zip_error": sorted_zip_error,
        "mode": mode,
    }


def _safe_error_details(details: str, env: dict[str, str]) -> str:
    for name in CREDENTIAL_ENV_VARS:
        secret = env.get(name)
        if secret:
            details = details.replace(secret, "[redacted]")
    return details[:4000] or "The process returned an error without details."


def _clear_uploaded_result() -> None:
    result = st.session_state.get("current_result") or {}
    if result.get("mode", "").startswith("Uploaded"):
        st.session_state.pop("current_result", None)


def _run_cli(
    work_dir: Path, args: list[str], env: dict[str, str], mode: str
) -> tuple[dict | None, str | None]:
    try:
        result = subprocess.run(
            [sys.executable, "run_poc.py", *args],
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
            timeout=UPLOAD_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return None, "Processing exceeded the 5-minute limit. Please try a smaller sample."

    if result.returncode:
        details = _safe_error_details((result.stderr or result.stdout).strip(), env)
        return None, f"Processing failed.\n\n{details}"

    return _load_results(work_dir, mode), None


def run_synthetic_demo() -> tuple[dict | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="gaik-demo-") as temp_dir:
        work_dir = Path(temp_dir) / "poc"
        _copy_project(work_dir)
        result, error = _run_cli(
            work_dir,
            ["--synthetic", "--local-only"],
            _runtime_env(allow_ai=False),
            "Synthetic demo · local-only",
        )
        return result, error


def _safe_upload_name(name: str) -> str:
    basename = name.replace("\\", "/").rsplit("/", 1)[-1]
    if basename in ("", ".", "..") or "\x00" in basename or len(basename) > 255:
        raise ValueError("An uploaded file has an invalid filename.")
    return basename


def _validate_uploads(uploaded_files: list) -> list[tuple[object, str]]:
    if not uploaded_files:
        raise ValueError("Select at least one file to process.")
    if len(uploaded_files) > MAX_UPLOAD_FILES:
        raise ValueError(f"Upload no more than {MAX_UPLOAD_FILES} files at a time.")

    prepared = []
    seen_names = set()
    total_size = 0
    max_file_bytes = MAX_UPLOAD_FILE_MB * 1024**2
    for uploaded_file in uploaded_files:
        name = _safe_upload_name(uploaded_file.name)
        normalized_name = name.casefold()
        if normalized_name in seen_names:
            raise ValueError("Uploaded filenames must be unique.")
        seen_names.add(normalized_name)

        size = uploaded_file.size
        if size > max_file_bytes:
            raise ValueError(f"Each file must be no larger than {MAX_UPLOAD_FILE_MB} MB.")
        total_size += size
        if total_size > MAX_TOTAL_UPLOAD_BYTES:
            raise ValueError(
                f"Total upload size must be no larger than "
                f"{MAX_TOTAL_UPLOAD_BYTES // 1024**2} MB."
            )
        prepared.append((uploaded_file, name))
    return prepared


def run_uploaded_files(
    uploaded_files: list, allow_ai: bool
) -> tuple[dict | None, str | None]:
    try:
        prepared = _validate_uploads(uploaded_files)
    except ValueError as exc:
        return None, str(exc)

    with tempfile.TemporaryDirectory(prefix="gaik-upload-") as temp_dir:
        work_dir = Path(temp_dir) / "poc"
        _copy_project(work_dir)
        sample_dir = work_dir / "sample_input"
        sample_dir.mkdir(parents=True, exist_ok=True)
        for uploaded_file, name in prepared:
            (sample_dir / name).write_bytes(uploaded_file.getbuffer())

        mode = "AI-enabled" if allow_ai else "local-only"
        args = [] if allow_ai else ["--local-only"]
        return _run_cli(work_dir, args, _runtime_env(allow_ai), mode)


def _render_results(result: dict) -> None:
    result.setdefault("review_log", [])
    result.setdefault("review_revision", 0)
    result.setdefault("review_editor_id", uuid.uuid4().hex)
    review_notice = result.pop("review_notice", None)
    if review_notice:
        st.success(review_notice)
    index = result["index"]
    counts = Counter(item["bucket"] for item in index)

    st.subheader(f"Results — {result['mode']}")
    columns = st.columns(3)
    labels = {
        "evidence_supported": "Evidence-supported · still needs review",
        "arguable": outputs.BUCKET_LABELS["arguable"],
        "trash": outputs.BUCKET_LABELS["trash"],
    }
    for column, bucket in zip(columns, labels):
        column.metric(labels[bucket], counts.get(bucket, 0))

    st.subheader("Routing proposals")
    st.caption(
        "Select approve, edit, or reject for each proposal, then save. Changes and the "
        "review log stay in this session; no reviewer identity is stored."
    )
    if result["queue"]:
        editor_rows = [
            {
                "item_id": item["item_id"],
                "file": item["file"],
                "bucket": outputs.BUCKET_LABELS.get(item["bucket"], item["bucket"]),
                "category": item["category"],
                "proposed_team": item.get("proposed_team") or "",
                "routing_quote": item.get("routing_quote") or "",
                "decision": item.get("status", "pending"),
            }
            for item in result["queue"]
        ]
        edited_rows = st.data_editor(
            editor_rows,
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            disabled=["item_id", "file", "bucket", "routing_quote"],
            column_config={
                "decision": st.column_config.SelectboxColumn(
                    "Decision",
                    options=["pending", "approved", "edited", "rejected"],
                    required=True,
                )
            },
            key=f"review_editor_{result['review_editor_id']}_{result['review_revision']}",
        )
        if st.button("Save review decisions", key=f"save_review_{result['review_editor_id']}"):
            try:
                changed_count = outputs.apply_review_decisions(
                    result["queue"],
                    edited_rows,
                    result["review_log"],
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                if changed_count:
                    result["review_revision"] += 1
                result["review_notice"] = f"Saved {changed_count} review change(s) to this session."
                st.rerun()
    else:
        st.write("No routing proposals were produced.")

    with st.expander("All processed files"):
        display_index = [
            {
                **item,
                "bucket": outputs.BUCKET_LABELS.get(item["bucket"], item["bucket"]),
            }
            for item in index
        ]
        st.dataframe(display_index, width="stretch", hide_index=True)

    st.subheader("Processing report")
    st.markdown(result["report"])
    st.download_button(
        "Download processing report",
        data=result["report"],
        file_name="processing_report.md",
        mime="text/markdown",
    )
    st.download_button(
        "Download review queue",
        data=json.dumps(result["queue"], indent=2, ensure_ascii=False),
        file_name="review_queue.json",
        mime="application/json",
    )
    review_log = "\n".join(
        json.dumps(entry, ensure_ascii=False) for entry in result["review_log"]
    )
    st.download_button(
        "Download review log",
        data=f"{review_log}\n" if review_log else "",
        file_name="review_log.jsonl",
        mime="application/x-ndjson",
    )
    if result["sorted_zip"] is not None:
        st.download_button(
            "Download sorted files (ZIP)",
            data=result["sorted_zip"],
            file_name="sorted_files.zip",
            mime="application/zip",
        )
    elif result["sorted_zip_error"]:
        st.warning(result["sorted_zip_error"])


st.set_page_config(page_title="File dump PoC", layout="wide")
st.title("Mixed File Dump — PoC")
st.caption("Synthetic demo and password-protected sample-data testing")
st.info(
    "Uploads are processed on the Streamlit host. Temporary working files are removed "
    "after each run, but Streamlit may retain uploaded bytes during your browser session. "
    "AI processing is off by default; enabling it may send relevant content to configured "
    "providers. Use only data you are authorized to upload. This PoC is not for production "
    "or sensitive customer data."
)

if st.button("Run synthetic demo", type="primary"):
    st.session_state.pop("current_result", None)
    with st.spinner("Generating test files and running local intake..."):
        demo_result, error = run_synthetic_demo()
    if error:
        st.error(error)
    else:
        st.session_state["current_result"] = demo_result

with st.expander("Test with your own files", expanded=True):
    upload_password = _configured_setting("UPLOAD_PASSWORD")
    if not isinstance(upload_password, str) or not upload_password.strip():
        st.session_state.pop("uploads_authorized", None)
        _clear_uploaded_result()
        st.warning(
            "Uploads are locked. Configure UPLOAD_PASSWORD in Streamlit Secrets or in "
            "poc/.env to enable them."
        )
    elif len(upload_password) < 12:
        st.session_state.pop("uploads_authorized", None)
        _clear_uploaded_result()
        st.error("UPLOAD_PASSWORD must be at least 12 characters; uploads remain locked.")
    else:
        auth_key = _password_attempt_key()
        if st.session_state.get("uploads_authorized"):
            if st.button("Lock uploads and clear results"):
                st.session_state.pop("uploads_authorized", None)
                st.session_state.pop("current_result", None)
                st.session_state["sample_data_uploader_revision"] = (
                    st.session_state.get("sample_data_uploader_revision", 0) + 1
                )
        else:
            lock_seconds = _PASSWORD_LIMITER.lock_seconds(auth_key)
            if lock_seconds:
                st.error(
                    f"Too many incorrect attempts. Try again in about "
                    f"{(lock_seconds + 59) // 60} minute(s)."
                )
            else:
                with st.form("upload_access_form"):
                    entered_password = st.text_input("Upload access password", type="password")
                    unlock_submitted = st.form_submit_button("Unlock upload testing")
                if unlock_submitted:
                    if hmac.compare_digest(
                        entered_password.encode("utf-8"), upload_password.encode("utf-8")
                    ):
                        _PASSWORD_LIMITER.clear(auth_key)
                        st.session_state["uploads_authorized"] = True
                    else:
                        remaining = _PASSWORD_LIMITER.record_failure(auth_key)
                        if remaining <= 0:
                            st.error("Too many incorrect attempts. Uploads are locked for 15 minutes.")
                        else:
                            st.error(
                                f"Incorrect upload access password. {remaining} attempt(s) "
                                "remain before a 15-minute lockout."
                            )

        if st.session_state.get("uploads_authorized"):
            upload_revision = st.session_state.get("sample_data_uploader_revision", 0)
            st.caption(
                f"Upload up to {MAX_UPLOAD_FILES} files, {MAX_UPLOAD_FILE_MB} MB each "
                f"({MAX_TOTAL_UPLOAD_BYTES // 1024**2} MB total). ZIP/TAR archives are supported."
            )
            uploaded_files = st.file_uploader(
                "Choose files",
                accept_multiple_files=True,
                max_upload_size=MAX_UPLOAD_FILE_MB,
                key=f"sample_data_uploader_{upload_revision}",
            )
            allow_ai = st.checkbox(
                "Allow configured AI providers to process relevant content",
                value=False,
                key=f"upload_allow_ai_{upload_revision}",
                help=(
                    "Off by default. Configure provider settings in Streamlit Secrets or "
                    "poc/.env. The providers are selected in config.yaml."
                ),
            )
            if allow_ai:
                st.warning(
                    "AI-enabled processing may send relevant file content to the providers "
                    "configured for this PoC. Check the processing report for external steps."
                )
            upload_consent = st.checkbox(
                "I understand these files are uploaded to the Streamlit host, and AI may "
                "receive relevant content if I enable it.",
                key=f"upload_consent_{upload_revision}",
            )
            if st.button(
                "Process uploaded files",
                disabled=not uploaded_files or not upload_consent,
            ):
                st.session_state.pop("current_result", None)
                with st.spinner("Processing uploaded files..."):
                    upload_result, error = run_uploaded_files(uploaded_files, allow_ai)
                st.session_state["sample_data_uploader_revision"] = (
                    st.session_state.get("sample_data_uploader_revision", 0) + 1
                )
                if error:
                    st.error(error)
                else:
                    upload_result["mode"] = f"Uploaded files · {upload_result['mode']}"
                    st.session_state["current_result"] = upload_result

result = st.session_state.get("current_result")
if result and (
    not result["mode"].startswith("Uploaded") or st.session_state.get("uploads_authorized")
):
    if st.button("Clear displayed results"):
        st.session_state.pop("current_result", None)
        st.session_state["sample_data_uploader_revision"] = (
            st.session_state.get("sample_data_uploader_revision", 0) + 1
        )
    else:
        _render_results(result)
