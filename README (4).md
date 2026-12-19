# Blanket Run frontend

## Run locally

1. Open this `frontend` folder in Visual Studio Code.
2. Install the **Live Server** extension if it is not already installed.
3. Right-click `index.html` and choose **Open with Live Server**.
4. The landing page is static until the backend is deployed. Login, registration, stats and dashboard API actions need a valid API Gateway URL.

## Connect the backend

After the AWS SAM stack is deployed, open `config.js` and set the `ApiBase` output URL:

```js
window.BLANKET_CONFIG = {
  API_BASE: "https://YOUR_API_ID.execute-api.ap-south-1.amazonaws.com"
};
```

The template uses the API Gateway `$default` stage, so do not append `/prod`.

## Role dashboards

- `donor.html`: donors create and track donations.
- `shelter.html`: shelters create requests and monitor matching.
- `volunteer.html`: volunteers claim and complete delivery tasks.

`common.js` contains UI helpers only. Its role guard is not a security feature. All authorization and ownership checks happen in the Lambda backend.
