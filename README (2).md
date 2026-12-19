# Blanket Run backend (AWS SAM)

Backend for the existing Blanket Run frontend. It preserves the endpoint paths and request field names used by `frontend/api.js` and the donor/shelter/volunteer dashboard scripts.

## Architecture

- API Gateway HTTP API: HTTPS routes and Cognito JWT verification.
- Amazon Cognito User Pool: email/password authentication and immutable `custom:role` claim.
- One Python 3.13 Lambda: route handling, role/ownership checks, matching and task updates.
- Four DynamoDB on-demand tables: Users, Donations, Requests and Tasks.
- EventBridge schedule: retries remaining automatic matches every five minutes.

The Lambda is intentionally a single function for this hackathon build so there is one deployment unit and one IAM role to understand. It still applies role checks per route and ownership checks in the backend.

## Important demo security choices

- `GET /tasks/available` returns only a coarse pickup and destination label, and withholds donor notes that could contain personal information. The locality label uses the final comma-separated component (or a generic label if the address has only one component); this is a privacy-first heuristic, not geocoding. After a volunteer claims a task, the claim response and `GET /tasks/mine` return the exact route details.
- API Gateway validates Cognito JWT signatures, issuer and audience. The Cognito app client explicitly reads `custom:role` so the claim is present in the ID token, while the attribute is immutable and excluded from app-client write permissions. The Lambda reads the authenticated `sub` and `custom:role` claims; it never trusts a role or owner ID sent in a request body.
- Matching decrements the donation and request remaining quantities and creates the task in one DynamoDB transaction. A conditional write ensures that simultaneous matches cannot reserve the same remaining quantity twice.
- Task claiming is an atomic conditional transaction. Only one volunteer can change a task from `available` to `assigned`.
- Matching runs immediately after creating a donation/request, and EventBridge retries still-open items every five minutes.
- The current demo registration flow automatically verifies the email attribute so a user can log in immediately. This is convenient for the hackathon but is **not suitable for production**; a public release should add a real email-verification flow.

## Folder layout

```text
blanket-run/
├── frontend/                 # Complete role-based frontend
└── backend/
    ├── src/
    │   ├── app.py             # Lambda API routes and AWS operations
    │   └── domain.py          # Pure status, validation and location rules
    ├── tests/
    │   └── test_domain.py
    ├── requirements.txt
    ├── template.yaml
    └── README.md
```

## Before deployment

1. Install and configure the AWS CLI and AWS SAM CLI on Windows.
2. Confirm billing alerts are enabled in your AWS account.
3. Use `ap-south-1` (Mumbai) as the initial region. `ap-south-2` (Hyderabad) can be selected after enabling that opt-in Region in the AWS account.
4. Replace the CORS origin `*` with the exact Amplify frontend URL when it is known.
5. Do not put AWS access keys, passwords or Cognito secrets into frontend files or Git.

## Local checks

From this backend folder, open PowerShell and create an isolated Python environment:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m compileall src tests
```

The local tests validate the pure domain rules and the task-address privacy view. They do not connect to AWS.

If the AWS SAM CLI is installed, validate the template:

```powershell
sam validate --lint --template-file template.yaml
```

## Build and deploy (do not run until the local checks and region/billing settings are reviewed)

```powershell
sam build --template-file template.yaml
sam deploy --guided --template-file .aws-sam/build/template.yaml
```

During guided deployment:

- Stack name: `blanket-run`
- Region: `ap-south-1`
- Confirm changes before deploy: `Y`
- Allow SAM to create IAM roles: `Y`
- Save arguments to `samconfig.toml`: `Y`
- For `AllowedOrigin`, use `*` only for a temporary local/demo setup. After Amplify hosting is deployed, redeploy with the exact Amplify URL, for example `https://main.xxxxx.amplifyapp.com`.

After deployment, copy the `ApiBaseUrl` output into `frontend/config.js`:

```js
window.BLANKET_CONFIG = {
  API_BASE: "https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com"
};
```

The HTTP API uses the `$default` stage, so the base URL does **not** end with `/prod`.

## Known frontend change required

The shelter dashboard reads `shelterName`, `location` and `phone`, but the current landing-page registration form only sends `fullName`, email, password and role. Add shelter-only inputs to the registration form and include `shelterName`, `location` and `phone` in the `Api.register(...)` payload. A companion patch is included with the project download. Also change the registration success message so it does not tell users to check for a verification code; this demo auto-confirms accounts.

## Matching and status behavior

Donation and request statuses are derived from remaining/delivered quantities and task-state counters, rather than independently updated status strings. This prevents donor, shelter and volunteer screens from each becoming a separate source of truth. The `deliveryStatus` property on a shelter request is more detailed than the broad request `status`.

A scheduled matching sweep is a recovery mechanism, not a replacement for immediate matching. Each allocation transaction uses exact `quantityRemaining` conditions on both the donation and the request and puts the delivery task atomically. If a competing process changed either record, the transaction is cancelled and the matcher rereads both records before retrying.

## Testing scope

The included pure-Python tests cover status derivation, delivery-status precision, quantity validation and pickup-area masking. AWS integration tests still need to be run after deployment for Cognito sign-in, role boundaries, cross-user ownership, matching under concurrency, duplicate claims, cancellation conflicts and complete delivery. Do not treat passing the local tests as proof that the cloud resources are configured correctly.
