# Mixed File Dump PoC

A proof of concept for safely sorting mixed document dumps and producing source-traced
knowledge outputs.

## Deploy the demo

This repository is prepared for Streamlit Community Cloud:

1. Select the repository and `main` branch.
2. Set **Main file path** to `poc/app.py`.
3. In Advanced settings, choose Python 3.11. No secrets are needed.
4. Deploy and click **Run synthetic demo**.

The Cloud app processes only its built-in, invented test files. It makes no external AI
calls, accepts no uploads, and does not persist results or review decisions. It is a demo,
not a production service for real customer data.

## Run the CLI locally

Use Python 3.11 or newer:

```bash
python -m pip install -r poc/requirements.txt
python poc/run_poc.py --local-only --synthetic
```

For AI-enabled CLI runs, configure a provider in `poc/config.yaml` and credentials in
`poc/.env`. Those runs may send document content to the configured provider. See
`poc/README.md` for details.
