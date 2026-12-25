"""Turn the deployment manifest into the Compose project that FWD starts on its host."""

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / ".mprlab/deploy/resources.yml"
# The production sizes would reserve 16 GB.
SMALL_DATABASE = ["-c", "shared_buffers=128MB", "-c", "maintenance_work_mem=128MB"]


def read_manifest():
    return yaml.safe_load(MANIFEST.read_text())["mprlab_resources"]


def compose_project(private_values, tile_release):
    """Return the project, with local images, volumes, and ports instead of the production ones."""
    manifest = read_manifest()
    (project,) = manifest["targets"]["docker_compose"]["projects"]
    builds = {image["id"]: image["build"] for image in manifest["artifacts"]["container_images"]}
    imports = {image["id"]: image["existing"] for image in manifest["artifacts"]["imported_images"]}

    def service(declared):
        artifact = declared["image"]["artifact"]
        if artifact in builds:
            build = builds[artifact]
            image = {"build": {
                "context": str(ROOT / build["context"]), "dockerfile": str(ROOT / build["dockerfile"]),
                **({"target": build["target"]} if "target" in build else {}),
            }}
        else:
            image = {"image": "{repository}:{version}".format(**imports[artifact])}
        return {
            **image,
            "command": declared.get("command"),
            "depends_on": declared.get("depends_on", []),
            "environment": {
                item["name"]: private_values[item["input"]] if "input" in item else item["value"]
                for item in declared.get("environment", [])
            },
            "volumes": [
                *(f"{mount['volume']}:{mount['target']}{':ro' if mount.get('read_only') else ''}"
                  for mount in declared.get("mounts", [])),
                *(f"{ROOT / asset['source']}:{asset['target']}:ro" for asset in declared.get("assets", [])),
            ],
            "ports": [f"127.0.0.1::{port['container_port']}" for port in declared.get("ports", [])],
            "restart": "unless-stopped",
        }

    services = {declared["id"]: service(declared) for declared in project["services"]}
    services["timescale"]["command"] += SMALL_DATABASE
    services["timescale"]["ports"] = ["127.0.0.1::5432"]
    volumes = {volume["id"]: {} for volume in project["volumes"]}
    # The owner creates each production volume in this way.
    volumes["tile-release"] = {"driver": "local", "driver_opts": {"type": "none", "o": "bind", "device": tile_release}}
    return {"services": services, "volumes": volumes}


def write_compose_project(path, private_values, tile_release):
    path.write_text(json.dumps(compose_project(private_values, tile_release)))
