# Sydney Rail Map

A self-hosted map of the Sydney rail network. Suburban, intercity, metro, and light rail lines are drawn in the official Transport for NSW colours. Live trains use those same colours when a TfNSW API key is set.

NSR Tracker only colours the vehicle dots. This map colours the lines themselves. Shared corridors are drawn side by side so each colour stays visible. You can recolour any line; the choice is remembered in the browser.

## Run

```powershell
cd train-map
python -m pip install -r requirements.txt
python server.py
```

Open http://127.0.0.1:8787

## Portainer

The private image is `ghcr.io/kavie87/rail-map:latest`. GitHub builds it on each push to `main`. Portainer only pulls that image.

1. In Portainer, open **Registries** and add a custom registry: URL `ghcr.io`, username `kavie87`, password a GitHub token with the `read:packages` scope.
2. Add a stack, choose **Web editor**, and paste `compose.yaml`.
3. Add an environment variable named `TFNSW_API_KEY` with your Transport for NSW token.
4. Deploy the stack.

The container listens on port 8787. The first start downloads the GTFS timetables and builds a local index, which takes about a minute. After a new image is published, use **Pull and redeploy** on the stack.

## Live trains

1. Create a free application at https://opendata.transport.nsw.gov.au/
2. Copy the API key.
3. Click **API key** on the map and paste it.

The key is written to `config.json` and is only used by this server. You can also set `TFNSW_API_KEY` instead of using the form.

The coloured lines work without a key.

## Refresh the geometry

Route shapes come from the TfNSW Sydney Train Routes dataset and the public GTFS routes feature service (CC BY 4.0).

```powershell
python build_lines.py
```

Restart the server after a rebuild.
