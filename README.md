# EdiPro: Healthcare X12 EDI Command Center

EdiPro is a full-stack, enterprise-grade web application tailored specifically for uploading, parsing, validating, and auditing HIPAA X12 EDI healthcare transactions (such as 837 Medical Claims, 835 Remittance Advice, and 834 Member Enrollments).

## How We Solve the EDI Parsing Problem

Healthcare Electronic Data Interchange (EDI) standards are historically rigid, notoriously difficult to read, and heavily reliant on antiquated enterprise software. EdiPro modernizes this ecosystem through a decoupled, three-tier architecture:

1. **The Core Engine (`validedi` Library):** Instead of tangling parser logic with business APIs, we abstracted the heavy lifting of X12 segment chunking, delimiter detection, and standard SNIP compliance into a high-performance standalone Python library known as `validedi`.
2. **The Scalable Backend (FastAPI + AWS):** Our Python backend seamlessly ingests files, streams them through the `validedi` parser, securely maps artifacts into AWS S3 storage, and tracks all audit findings/errors persistently inside an AWS RDS PostgreSQL database. It also acts as the middleware for LLM-assisted explanations and Azure cloud functions.
3. **The Sleek UI (React + Vite):** A modern, responsive dashboard where auditors and medical billers can visually drag-and-drop batch archives. The UI reconstructs the abstract EDI structures into interactive node trees, complete with real-time error reporting and seamless discrepancy monitoring.

---

## The `validedi` Core Library

EdiPro is powered fundamentally by the **`validedi`** library (`v0.3.5`). This is a proprietary, modular Python package purpose-built for the complexities of healthcare X12 files.

### Key Capabilities:
* **Headers & Delimiter Detection:** Parses the `ISA`, `GS`, `ST`, and `BHT` headers to automatically identify transaction types and dynamically infer segment, element, and sub-element delimiters.
* **Hierarchical Node Tree Generation:** Synthesizes raw strings into an object-oriented segment tree. It maps 1000/2000 loops perfectly into manageable data frames without losing exact line positions or reference mapping.
* **Granular Validation Engine:** Runs extensive rule-checks over the nodes, asserting required SNIP levels. It strictly enforces element formats (NPIs, ZIP codes, ICD-10 dates, amount thresholds) and tests cross-segment conditions (e.g. CAS/CLP mappings in 835s, or duplicate INS qualifiers in 834s).
* **Machine-Readable JSON Output:** Reduces raw `.edi` files into beautifully structured JSON, isolating errors into actionable `"issues"` arrays with explicit line definitions, and packaging raw data into a strictly defined `structured_data` schema.

### Implementing `validedi` in Python
If you are developing custom scripts or integrating the library outside of this web application, you can use `validedi` natively in Python:

**1. Parse an EDI File**
```python
from validedi import parse

result = parse('claim.edi')

# Access parsed data easily
print(f"Transaction: {result.envelope.transaction_type}")
print(f"From: {result.envelope.sender_id}")
print(f"To: {result.envelope.receiver_id}")
print(f"Loops: {len(result.loops)}")
```

**2. Evaluate Compliance Constraints**
```python
from validedi import validate

result = validate('claim.edi')

if result.is_valid:
    print("File is valid!")
else:
    print(f"Found {result.error_count} errors")
    for error in result.errors:
        print(f"  • [{error.code}] {error.segment_id}: {error.message}")
        if error.suggestion:
            print(f"    Fix: {error.suggestion}")
```

**3. Loop Navigation**
```python
from validedi import parse

result = parse('claim.edi')

# Navigate hierarchical loops
for loop in result.loops:
    if loop.loop_id == '2000A':  # Billing Provider
        for segment in loop.segments:
            if segment.segment_id == 'NM1':
                print(f"Provider Name: {segment.elements[2]}")
```

**4. LLM-Powered Explanations (Any Provider)**
```python
from validedi import parse, validate
from validedi.llm import explain

edi_result = parse('claim.edi')
val_result = validate(edi_result)

# Explain plain English using an attached LLM hook (e.g. GPT-4, Groq, Bedrock, Gemini)
def my_llm(prompt: str) -> str:
    # insert your LLM API call logic here
    return response_text

result = explain(edi_result, val_result, llm=my_llm)
print(result.report)
```

---

## Local Implementation Guide

Follow these steps to clone, configure, and execute the repository on your local machine.

### 1. Prerequisites
- **Node.js** (v18+)
- **Python** (v3.12+)
- Access to an active AWS RDS Database and AWS S3 Bucket.
- Access to a Firebase Project (for Auth & User roles).

### 2. Configure Environment Variables
You must set up your security configurations. **Do not** expose these files to version control.

**Backend Configuration (`backend/.env`):**
```ini
DATABASE_URL=postgresql+asyncpg://<username>:<password>@<aws-rds-endpoint>:5432/postgres
AWS_ACCESS_KEY_ID=<your-aws-access-key>
AWS_SECRET_ACCESS_KEY=<your-aws-secret-key>
AWS_REGION=<aws-region>
S3_BUCKET_NAME=<s3-bucket-name>
GROQ_API_KEY=<your-groq-api-key>
FIREBASE_SERVICE_ACCOUNT_JSON={"type": "service_account", "project_id": "...", ...}
RBAC_BOOTSTRAP_ADMIN_EMAILS=your.email@gmail.com
```

**Frontend Configuration (`stitch/.env` for local testing):**
```ini
VITE_API_BASE_URL=http://localhost:8000
VITE_FIREBASE_API_KEY=<firebase-api-key>
VITE_FIREBASE_AUTH_DOMAIN=<firebase-auth-domain>
VITE_FIREBASE_PROJECT_ID=<firebase-project-id>
...
```

### 3. Run the Backend (FastAPI)
The backend leverages Uvicorn, SQLAlchemy, and our `validedi` lib.

```powershell
cd backend
# Create and activate a clean virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\activate

# Install the validedi parser alongside web dependencies
python -m pip install -r requirements.txt

# Start the FastApi Server on port 8000
python -m uvicorn app.main:app --reload --port 8000
```

### 4. Run the Frontend (React Vite)
The frontend utilizes TailwindCSS and interacts seamlessly with Firebase hooks.

```powershell
cd stitch

# Install Node modules
npm install

# Start the Vite development server (usually port 5173)
npm run dev
```

### 5. Deployment Architecture
* **Frontend:** Pushed directly via GitHub Actions to **GitHub Pages**. COOP headers are safely disabled on the backend to permit cross-window popup authenticated flows.
* **Backend:** Leverages Azure App Service running Linux/Python Containers. During Azure pipeline deployment, ensure the Azure App Service `Configuration/Environment Variables` manually matches the `.env` settings mentioned in Step 2.
