# Chatter deploy guide (GCP Cloud Run)

## 1. Get the vault into git (one-time, on your machine)

Obsidian Sync has no API for third-party apps, so the cloud app reaches the vault through a
private git repo. Obsidian Sync keeps running on top — git is just the bridge to GCP.

1. Create a **private** GitHub repo, e.g. `obsidian-vault` (empty, no README).
2. Generate a fine-grained GitHub PAT with **Contents: read/write** on that repo.
3. In Obsidian: install the **Obsidian Git** community plugin. Settings →
   `Vault backup interval (minutes)` = 5, and set the plugin's `Commit`/`Push` to the new
   remote. Or run from the vault folder:
   ```bash
   cd ~/Documents/ObsidianVault/main
   git init -b main
   git add -A && git commit -m "initial"
   git remote add origin https://<PAT>@github.com/<you>/obsidian-vault.git
   git push -u origin main
   ```
4. Verify the roundtrip from a scratch dir before going further:
   ```bash
   git clone https://<PAT>@github.com/<you>/obsidian-vault.git /tmp/verify
   ls /tmp/verify
   ```

## 2. Build and push the image

```bash
cd /home/gazerah/Documents/chatter
gcloud auth login
gcloud config set project <PROJECT_ID>
gcloud builds submit --tag gcr.io/<PROJECT_ID>/chatter
```

## 3. Deploy to Cloud Run

```bash
# one-time: create secrets
printf '%s' "<your-deepseek-key>" | gcloud secrets create deepseek_key --data-file=-
printf '%s' "<your-vault-git-pat>" | gcloud secrets create vault_git_token --data-file=-
printf '%s' "<a-random-app-token>"    | gcloud secrets create app_token --data-file=-

gcloud run deploy chatter \
  --image gcr.io/<PROJECT_ID>/chatter \
  --platform managed --region us-central1 \
  --allow-unauthenticated=false \
  --memory 2Gi --cpu 2 \
  --min-instances 0 --max-instances 1 \
  --timeout 300 \
  --set-secrets DEEPSEEK_API_KEY=deepseek_key:latest,VAULT_GIT_TOKEN=vault_git_token:latest,APP_TOKEN=app_token:latest \
  --set-env-vars VAULT_GIT_URL=https://github.com/<you>/obsidian-vault.git,VAULT_GIT_BRANCH=main,VAULT_DIR=/tmp/vault
```

If you want the URL gated by the token only (no Google sign-in), also pass
`--no-allow-unauthenticated` and reach it via `gcloud run services proxy` or a
Cloud Run IAP setup. Simplest cheap option: keep the service private and use
`gcloud run services proxy chatter` to open a local tunnel, then visit
`http://localhost:8080` and log in with `APP_TOKEN`.

## 4. Verify

```bash
TOKEN=<your-app-token>
URL=$(gcloud run services describe chatter --format 'value(status.url)')

curl -N -X POST "$URL/chat" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message":"web-search the latest DeepSeek V4 pricing and save a note to my vault"}'
```

Expected: an SSE stream of `text` + `tool_result` events ending in a `note_change`, then a
new commit on the `obsidian-vault` remote, and the note visible in Obsidian within ~5 min.

## 5. Undo

`POST /undo` (with the bearer token) reverts the last chatter commit. The full history of
vault changes is in `GET /changes`.

## Notes

- Cold start pulls the vault + builds the index; ~38 notes takes a few seconds. Scale-to-zero
  means it costs ~nothing while idle.
- The e5 embedding model is baked into the image (layer cached at build time), so cold starts
  do not re-download 470 MB.
- `WEB_SEARCH=true` enables DeepSeek's server-side `web_search` tool; set `false` to disable.
