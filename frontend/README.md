# Tapsey web app

This Next.js app provides Tapsey's chat, résumé review, job evaluation, and application tracking screens. It consumes the FastAPI backend through the `/backend/api/v1` proxy.

Run locally with `npm install` and `npm run dev`. Use `npm run lint`, `npx tsc --noEmit`, and `npm run build` to check changes. Backend and deployment setup are documented in the [root README](../README.md).

The `tal` prefixes in CSS tokens, environment variables, cookies, and API paths are compatibility identifiers. Displayed product copy and browser metadata use **Tapsey**.
