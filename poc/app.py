from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import streamlit as st

PROJECT_DIR = Path(__file__).resolve().parent
PROVIDER_SECRETS = (
    "AZURE_API_KEY",
    "OPENAI_API_KEY",
    "AITTA_API_KEY",
    "AITTA_API_TOKEN",
    "AITTA_TOKEN",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_SERVICE_ACCOUNT_JSON",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_FOUNDRY_API_KEY",
    "LITELLM_API_KEY",
    "LOCAL_TRANSCRIBER_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
)


def run_synthetic_demo() -> tuple[dict | None, str | None]:
    with tempfile.TemporaryDirectory(prefix="gaik-demo-") as temp_dir:
        work_dir = Path(temp_dir) / "poc"
        shutil.copytree(
            PROJECT_DIR,
            work_dir,
            ignore=shutil.ignore_patterns(
                ".env", ".git", ".streamlit", ".venv", "__pycache__", "output", "sample_input"
            ),
        )

        env = os.environ.copy()
        for name in PROVIDER_SECRETS:
            env.pop(name, None)
        env.pop("WIZARD_RUN_ID", None)
        env["LOCAL_ONLY"] = "1"

        try:
            result = subprocess.run(
                [sys.executable, "run_poc.py", "--synthetic", "--local-only"],
                cwd=work_dir,
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return None, "The synthetic run exceeded the 3-minute limit. Please try again."

        if result.returncode:
            details = (result.stderr or result.stdout).strip()
            return None, f"The synthetic run failed.\n\n{details}"

        output_dir = work_dir / "output"
        return {
            "index": json.loads((output_dir / "sorted_index.json").read_text(encoding="utf-8")),
            "queue": json.loads((output_dir / "review_queue.json").read_text(encoding="utf-8")),
            "report": (output_dir / "processing_report.md").read_text(encoding="utf-8"),
        }, None


st.set_page_config(page_title="File dump PoC", layout="wide")
st.title("Mixed File Dump — PoC")
st.caption("Synthetic-data demonstration for Streamlit Community Cloud")
st.info(
    "This public demo creates and processes invented test files only. It does not accept "
    "uploads, call an AI provider, or persist results between runs. Do not use it for "
    "real or confidential data."
)

if st.button("Run synthetic demo", type="primary"):
    st.session_state.pop("demo_result", None)
    with st.spinner("Generating test files and running local intake..."):
        demo_result, error = run_synthetic_demo()
    if error:
        st.error(error)
    else:
        st.session_state["demo_result"] = demo_result

demo = st.session_state.get("demo_result")
if demo:
    index = demo["index"]
    counts = Counter(item["bucket"] for item in index)

    st.subheader("Processing summary")
    columns = st.columns(3)
    for column, bucket in zip(columns, ("approved", "arguable", "trash")):
        column.metric(bucket.title(), counts.get(bucket, 0))

    st.subheader("Routing proposals")
    st.caption("Proposals are shown for review; this demo does not record review decisions.")
    if demo["queue"]:
        st.dataframe(demo["queue"], width="stretch", hide_index=True)
    else:
        st.write("No routing proposals were produced.")

    with st.expander("All processed files"):
        st.dataframe(index, width="stretch", hide_index=True)

    st.subheader("Processing report")
    st.markdown(demo["report"])

    st.download_button(
        "Download processing report",
        data=demo["report"],
        file_name="processing_report.md",
        mime="text/markdown",
    )
    st.download_button(
        "Download review queue",
        data=json.dumps(demo["queue"], indent=2, ensure_ascii=False),
        file_name="review_queue.json",
        mime="application/json",
    )
