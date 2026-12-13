# Sydney Rail Map

A self-hosted map of the Sydney rail network, plus the NSW TrainLink country lines beyond the intercity terminals. Suburban, intercity, metro, and light rail lines use the Transport for NSW colours. The country lines are one indigo. Live trains appear when you add your own API key.

The coloured lines work with no key. The key is only used by your copy of this server to ask Transport for NSW for positions. It is not stored in this repository.

Route shapes and colours are © Transport for NSW, CC BY 4.0. Map tiles are © OpenStreetMap contributors, via OpenFreeMap. This project is not endorsed by Transport for NSW.

## Use your own key

1. Create a free application at https://opendata.transport.nsw.gov.au/
2. Copy the API key.
3. Put it in the config folder on the server, in a file named `.env`. The map page has no key field.

On the host that file is `/docker/rail-config/.env`:

```text
TFNSW_API_KEY=your-token-here
```

Create the folder first if it is not there. The key is not written into the image and it is not in this repository.

Pulling a new image replaces the program only. It does not replace `/docker/rail-config`. Leave the key out of the Portainer stack environment. Portainer clears stack environment variables when the stack is updated, and that was wiping the key. An empty stack variable does not erase the file.

If the stack environment still has a key the first time this version starts, the server copies it into `/docker/rail-config/.env` and keeps that copy. Later updates can clear the stack variable and the file stays.

## Run with Docker

```bash
docker compose up -d
```

Open http://127.0.0.1:8787

`compose.yaml` is:

```yaml
services:
  rail-map:
    image: ghcr.io/kavie87/rail-map:latest
    container_name: Rail-Map
    ports:
      - "8787:8787"
    environment:
      CONFIG_PATH: /app/config/config.json
    volumes:
      - /docker/rail-config:/app/config
    restart: unless-stopped
```

The first start downloads the timetables and builds a local index. That takes about a minute.

The map page cannot show, add, or remove the key. Visitors only see the trains.

In Portainer, add a stack with the web editor and paste that compose file. Put the key in `/docker/rail-config/.env`, not in the stack environment. If the image is private to the registry, use **Build** from this repository instead of pulling it.

## Run without Docker

```bash
python -m pip install -r requirements.txt
python server.py
```

Open http://127.0.0.1:8787

## Help wanted

I built this for myself and I would like people to collaborate on it. The line colours, the way shared tracks are drawn, and the split between heritage trains and other workings are all still rough. If you know the Sydney network, or you just want to make the map better, please open an issue or a pull request. Tell me what looks wrong and, if you can, what it should do instead.
