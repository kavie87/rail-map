# Build and review RC.4

Use the pinned NSW extract and regional fallback documented in [the RC.3 build notes](rc3.md).
Run the overlay generation, tests and audits from the development checkout.

```sh
python build_service_corridors.py --regional-fallback public/corridors.geojson
python -m unittest discover -s tests
python audit_service_corridors.py public/service-corridors.geojson
python audit_service_terminals.py public/service-corridors.geojson
python tests/browser_compare.py before screenshots/rc3 --baseline v1.1.0-rc.3 --url http://127.0.0.1:8787/
python tests/browser_compare.py after screenshots/rc4 --url http://127.0.0.1:8787/
```

For the isolated Portainer stack, use `compose.rc4.yaml` after the versioned
image is published. The rollback tag is `ghcr.io/kavie87/rail-map:v1.1.0-rc.3`.
Keep the original configuration mount. Publishing requires approval and uses
the existing tag-triggered workflow on the reviewed development commit.
