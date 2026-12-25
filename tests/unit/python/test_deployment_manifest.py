"""The deployment manifest agrees with the files and names that it uses."""

import re
from pathlib import Path

import yaml

REPOSITORY = Path(__file__).resolve().parents[3]
MANIFEST = yaml.safe_load((REPOSITORY / ".mprlab/deploy/resources.yml").read_text())["mprlab_resources"]
TARGETS = MANIFEST["targets"]
(PROJECT,) = TARGETS["docker_compose"]["projects"]
SERVICES = {service["id"]: service for service in PROJECT["services"]}
(ROUTE,) = TARGETS["ingress"]["caddy"]["routes"]


def test_the_published_page_uses_the_services_of_the_deployment():
    page = (REPOSITORY / "frontend/public/index.html").read_text()
    replaced, origin = re.search(
        r"s#(<meta name=\"service-origin\" content=\"/\")#<meta name=\"service-origin\" content=\"(.+?)\"#",
        (REPOSITORY / "frontend/Dockerfile").read_text(),
    ).groups()
    assert replaced in page
    assert origin == f"https://{ROUTE['hostname']}"


def test_the_proxy_reaches_each_service_by_its_name_and_port():
    routes = (REPOSITORY / "images/nginx/service-routes.conf").read_text()
    addresses = dict(re.findall(r"set \$address ([a-z-]+):(\d+);", routes))
    assert addresses.keys() == SERVICES.keys() - {"proxy", "timescale"}
    for name, port in addresses.items():
        assert SERVICES[name]["ports"] == [{"container_port": int(port)}]


def test_the_public_route_waits_longer_than_the_proxy():
    routes = (REPOSITORY / "images/nginx/service-routes.conf").read_text()
    limit = int(re.search(r"proxy_read_timeout (\d+)s;", routes).group(1))
    transport = ROUTE["handlers"][0]["transport"]
    assert min(transport["response_header_timeout_seconds"], transport["read_timeout_seconds"]) > limit


def test_only_the_proxy_is_published_on_the_host():
    published = [name for name, service in SERVICES.items() if any("host_port" in port for port in service.get("ports", []))]
    assert published == ["proxy"]


def test_each_source_file_exists():
    builds = [image["build"] for image in MANIFEST["artifacts"]["container_images"]]
    builds += [bundle["source"] for bundle in MANIFEST["artifacts"]["web_bundles"]]
    assets = [asset["source"] for service in SERVICES.values() for asset in service.get("assets", [])]
    for path in [*assets, *(build["dockerfile"] for build in builds)]:
        assert (REPOSITORY / path).is_file(), path
    for build in builds:
        stages = re.findall(r" AS ([a-z-]+)$", (REPOSITORY / build["dockerfile"]).read_text(), flags=re.MULTILINE)
        assert build.get("target") in [*stages, None]
