# 💰 AI Personal Finance Assistant

An AI-powered personal finance dashboard built with **Python, Streamlit, SQLite, and an OpenAI-compatible LLM API**. Import transactions, review income and expenses, track monthly budgets, identify unusual spending, and ask questions about your financial data using a tool-calling assistant.

> **Authentication note:** This project currently does not implement application-user authentication. There is no login/registration flow, password storage, JWT issuance, or per-user authorization. The optional `LLM_API_KEY` is an API credential used for outbound requests to an LLM provider; it is not a user login token.

## Features

- **Financial dashboard:** income, expenses, savings, and savings-rate KPIs.
- **Transaction imports:** CSV and Excel files, plus PDF, PNG/JPG receipts, and TXT files.
- **AI extraction:** extract transactions from supported documents using an OpenAI-compatible chat-completions endpoint.
- **Data validation:** validate transaction fields and check that extracted amounts appear in the source text.
- **Automatic categorization:** categorize transactions based on their descriptions.
- **Duplicate detection:** SHA-256 fingerprints prevent duplicate transaction records from being inserted.
- **Budgets:** set monthly category budgets and view remaining amounts / over-budget status.
- **Spending analytics:** monthly totals, category spending, period comparisons, and unusual transactions.
- **Savings recommendations:** flag over-budget categories, rising spending, and other patterns.
- **AI finance assistant:** ask questions in natural language; the LLM selects from validated Python tools, while Python computes the financial results.

## Technology stack

| Area | Technology |
|---|---|
| User interface | Streamlit |
| Language | Python |
| Database | SQLite |
| Data processing | pandas |
| Data validation | Pydantic |
| Charts | Plotly |
| PDF extraction | pdfplumber |
| Receipt OCR | pytesseract, Pillow, Tesseract OCR |
| LLM integration | `requests` with an OpenAI-compatible HTTP API |
| Tests | pytest |

## Project structure

```text
finance_assistant/
├── app/
│   ├── agent.py             # Tool-calling finance assistant
│   ├── analytics.py         # Financial calculations and reports
│   ├── categorizer.py       # Transaction categorization
│   ├── cli.py               # CSV/Excel import command
│   ├── config.py            # Database path configuration
│   ├── db.py                # SQLite schema and database operations
│   ├── extraction.py        # PDF/image/text extraction and LLM client
│   ├── ingest.py            # CSV/Excel ingestion and validation
│   ├── models.py            # Transaction data model
│   ├── recommendations.py   # Savings recommendations
│   └── viewmodels.py        # DataFrames and display formatting
├── data/
│   └── .gitkeep
├── tests/                   # Automated tests
├── dashboard.py             # Streamlit application entry point
├── requirements.txt
├── .env.example
└── .gitignore
```

## Requirements

- Windows 10/11
- Python 3.10 or newer (Python 3.11 recommended)
- An LLM provider with an OpenAI-compatible chat-completions endpoint for AI extraction and assistant features
- Tesseract OCR installed and available on `PATH` if you want to process PNG/JPG receipts

## Installation on Windows

Open PowerShell in the project directory.

### 1. Create and activate a virtual environment

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run this for the current terminal session and activate again:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### 2. Install Python dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 3. Configure environment variables

Create your local `.env` file by copying the example:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```dotenv
# Optional for providers that do not require an API key
LLM_API_KEY=your_provider_api_key
LLM_API_URL=https://your-provider.example/v1/chat/completions
LLM_MODEL=your-model-name

# Optional; defaults to data/finance.db
FINANCE_DB_PATH=data/finance.db
```

Use the exact endpoint and model name supplied by your chosen provider. The application reads these values from the process environment. The repository's current code does not automatically load `.env` with `python-dotenv`; set the variables in your terminal/session or configure them in your IDE before launching Streamlit.

For the current PowerShell session, you can set them directly:

```powershell
$env:LLM_API_KEY="your_provider_api_key"
$env:LLM_API_URL="https://your-provider.example/v1/chat/completions"
$env:LLM_MODEL="your-model-name"
$env:FINANCE_DB_PATH="data/finance.db"
```

Do not commit `.env` or publish real API keys. The `.gitignore` excludes `.env` and local SQLite database files under `data/`.

### 4. Run the dashboard

```powershell
streamlit run dashboard.py
```

Streamlit will print a local URL (normally `http://localhost:8501`) to open in your browser.

## How to use the application

1. Open the **Import** tab.
2. Upload a CSV/Excel file or a supported PDF, image, or text document.
3. Select **Parse file** and review accepted and rejected rows.
4. Select **Import to database** to save valid transactions.
5. Use **Overview** to review financial KPIs, charts, unusual transactions, and saving opportunities.
6. Use **Budgets** to set a monthly limit for a spending category.
7. Use **Assistant** to ask questions about your imported financial data.

Supported upload formats in the dashboard: `.csv`, `.xlsx`, `.xls`, `.pdf`, `.png`, `.jpg`, `.jpeg`, and `.txt`. The application enforces a 10 MB upload/file limit in its import and extraction paths.

## Architecture and request flow

### 1. Dashboard and transaction import

```text
Browser
  |
  v
Streamlit dashboard.py
  |
  +--> CSV / Excel --> app.ingest.py ------------------+
  |                                                    |
  +--> PDF / image / TXT --> app.extraction.py          |
                              |                         |
                              +--> LLM API (when used)  |
                              |                         |
                              +--> validate extracted rows
                                                        |
                                                        v
                                              app.models.Transaction
                                                        |
                                                        v
                                                  app.db.py
                                                        |
                                                        v
                                                  SQLite database
```

Tabular files are parsed locally. PDF, image, and text extraction uses the configured LLM client after text/OCR extraction. Extracted rows are validated before being offered for import. A user reviews the parsed rows before confirming database insertion.

### 2. AI assistant request flow

```text
User question
     |
     v
Streamlit chat input
     |
     v
app.agent.ask()
     |
     +--> HttpLLMClient.complete()
     |        |
     |        +--> HTTP POST to configured LLM endpoint
     |             Authorization: Bearer <LLM_API_KEY> (only if key is set)
     |
     v
Decode LLM JSON response
     |
     +--> {"answer": "..."} ----------------------> Display answer
     |
     +--> {"tool": "...", "args": {...}}
                 |
                 v
           app.agent.run_tool()
                 |
                 +--> Pydantic argument validation
                 +--> Whitelisted Python tool
                 +--> SQLite reads / analytics
                 |
                 v
           Tool result added to transcript
                 |
                 +--> LLM receives result and continues
                 |
                 v
             Final answer
```

The assistant exposes a fixed set of tools, including `get_summary`, `spending_by_category`, `monthly_totals`, `budget_status`, `compare_periods`, `savings_recommendations`, and `unusual_transactions`. Tool arguments are validated with Pydantic. Python functions perform the financial calculations; the LLM chooses tools and explains their results rather than calculating financial totals itself. The agent has a maximum of five steps per question and truncates large tool results.

## Authentication, credentials, and tokens

### Application authentication

**Not implemented in the current code.**

The Streamlit dashboard does not contain login, registration, password verification, user identity management, or role/permission checks. The SQLite schema contains `transactions` and `budgets` tables; it does not contain users, password hashes, sessions, or refresh-token records.

`st.session_state` is used only to keep the chat transcript and pending import rows during the Streamlit session. It is not an application authentication system and should not be described as one.

### LLM API credential handling

The LLM client is `HttpLLMClient` in `app/extraction.py`.

- It reads `LLM_API_KEY`, `LLM_API_URL`, and `LLM_MODEL` from environment variables unless explicit constructor arguments are supplied.
- The API key defaults to an empty string.
- If a key is present, each outbound LLM request includes an HTTP header: `Authorization: Bearer <key>`.
- If no key is present, the Authorization header is omitted. This supports local or other endpoints that do not require a key.
- The client sends the model name and system/user messages as JSON in an HTTP POST request.
- The HTTP request uses a configurable timeout (60 seconds by default).
- On request failure, the code raises an error containing the exception type, not the API key or request URL.

### Token handling

The current code does **not** create, issue, validate, refresh, or persist application access tokens, JWTs, or OAuth tokens. The string in the Bearer authorization header is the configured provider API key; it is not a token issued by this application.

The LLM response is read from `choices[0].message.content`. The application does not store provider access tokens or implement token refresh.

### Security considerations

- Keep real credentials in local environment variables; never commit them to Git.
- `.gitignore` excludes `.env` and `data/*.db`.
- Use HTTPS for remote LLM endpoints.
- Treat imported financial documents and database files as sensitive personal data.
- The current app has no per-user access control. Do not expose it publicly or deploy it for multiple users without adding authentication, authorization, and appropriate data isolation.
- The current SQLite database is local application storage, not an encrypted multi-tenant database.
- The app does not implement provider-key rotation or OAuth refresh flows.

## Run the tests

With the virtual environment active:

```powershell
pytest -q
```

The test suite covers transaction validation and ingestion, database behavior and duplicate detection, analytics, recommendations, agent tool validation, and dashboard compilation.

## Optional: import tabular data using the CLI

The project includes a command-line importer for CSV and Excel files:

```powershell
python -m app.cli path\to\transactions.csv
```

You can specify a database path:

```powershell
python -m app.cli path\to\transactions.xlsx --db data\finance.db
```

Run these commands from the project root so Python can resolve the `app` package.

## Troubleshooting

**`Set LLM_API_URL and LLM_MODEL`**

Set `LLM_API_URL` and `LLM_MODEL`. Add `LLM_API_KEY` if your provider requires authentication.

**LLM request failed**

Check the provider URL, model identifier, API key, network connection, and provider availability. The configured URL must accept the OpenAI-compatible chat-completions request shape used by this project.

**Receipt image OCR is unavailable**

Install Tesseract OCR separately and ensure its executable is available on the Windows `PATH`. The Python package `pytesseract` is only a wrapper; it does not install the Tesseract engine itself.

**No transactions appear**

Import a supported file, review the parsed rows, and click **Import to database** to confirm insertion.

## Current limitations

- No application login or user accounts.
- No role-based authorization or multi-user data separation.
- No application-issued JWT/session-token system.
- `.env` is an example configuration file; the current code does not load it automatically.
- AI features require a configured compatible LLM endpoint; providers may have different authentication and usage limits.
- SQLite is intended for local/single-instance use in this project.

## License

No license file is currently included. Add a `LICENSE` file before describing the project as open source under a particular license.

## Author

**Farah Azeem**

GitHub: [@farahazeem345-byte](https://github.com/farahazeem345-byte)

---

*Built as a Python project for personal finance tracking, analytics, and AI-assisted financial insights.*
