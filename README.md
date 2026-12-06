# Sydney Rail Map

A self-hosted map of the Sydney rail network. Suburban, intercity, metro, and light rail lines are drawn in the Transport for NSW colours. Live trains appear when you add your own API key.

The coloured lines work with no key. The key is only used by your copy of this server to ask Transport for NSW for positions. It is not stored in this repository.

Route shapes and colours are © Transport for NSW, CC BY 4.0. Map tiles are © OpenStreetMap contributors, via OpenFreeMap. This project is not endorsed by Transport for NSW.

## Use your own key

1. Create a free application at https://opendata.transport.nsw.gov.au/
2. Copy the API key.
3. Start the map, open it, and click **API key**. Paste the key there.

You can also set the `TFNSW_API_KEY` environment variable and skip the form.

## Run with Docker

From this folder, put the key in a file named `.env`:

```text
TFNSW_API_KEY=your-token-here
```

Then:

```bash
docker compose up --build -d
```

Open http://127.0.0.1:8787

`compose.yaml` is:

```yaml
services:
  rail-map:
    image: ghcr.io/kavie87/rail-map:latest
    build: .
    ports:
      - "8787:8787"
    environment:
      TFNSW_API_KEY: ${TFNSW_API_KEY:-}
      TFNSW_LOCK_KEY: ${TFNSW_LOCK_KEY:-}
      CONFIG_PATH: /app/config/config.json
    volumes:
      - rail-config:/app/config
    restart: unless-stopped

volumes:
  rail-config:
```

The first start downloads the timetables and builds a local index. That takes about a minute. The key stays in the `rail-config` volume, or in `.env`, and is not written into the image.

On a copy that other people can open, set `TFNSW_LOCK_KEY=1` as well. The server then uses only `TFNSW_API_KEY` from Compose. The page hides the API key button, and it refuses any request to add, change, or remove the key. The key itself is never sent to the browser.

In Portainer, add a stack with the web editor, paste that compose file, and set `TFNSW_API_KEY` in the stack environment. If the image is private to the registry, use **Build** from this repository instead of pulling it.

## Run without Docker

```bash
python -m pip install -r requirements.txt
python server.py
```

Open http://127.0.0.1:8787

## Help wanted

I built this for myself and I would like people to collaborate on it. The line colours, the way shared tracks are drawn, and the split between heritage trains and other workings are all still rough. If you know the Sydney network, or you just want to make the map better, please open an issue or a pull request. Tell me what looks wrong and, if you can, what it should do instead.
