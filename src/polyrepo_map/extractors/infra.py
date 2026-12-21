"""Central GitOps / infrastructure repository reverse-mapping extractor (K8s, Flux, Caddy, Compose)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import iter_source_files


def extract_infra_deployments(cfg: SysmapConfig, services: List[dict]) -> dict:
    if not cfg.infra_repos:
        return {"enabled": False, "repos": []}

    # Match by service repo name or configured aliases (strip registry host from image name to avoid false matches)
    service_matchers: List[tuple[str, List[str]]] = []
    for s in services:
        if s["rel"] in cfg.infra_repos:
            continue
        tokens = [s["name"].lower(), *(a.lower() for a in s.get("aliases", []))]
        service_matchers.append((s["rel"], tokens))
    infra_reports: List[dict] = []

    def _image_repo_name(img: str) -> str:
        # e.g. registry.example.dev/my-app:v1@sha256:... -> my-app
        no_digest = img.split("@")[0]
        no_tag = no_digest.rsplit(":", 1)[0] if ":" in no_digest.split("/")[-1] else no_digest
        return no_tag.rsplit("/", 1)[-1].lower()

    for infra_rel in cfg.infra_repos:
        repo = cfg.workspace_root / infra_rel
        if not repo.is_dir():
            continue

        caddy_routes: List[dict] = []
        k8s_workloads: List[dict] = []
        linked_services: Dict[str, Set[str]] = {}

        for p in iter_source_files(
            repo,
            (".yaml", ".yml"),
            extra_filenames=("Caddyfile",),
            include_tests=False,
        ):
            rel_p = str(p.relative_to(repo))
            txt = p.read_text("utf-8", "ignore")

            # Caddyfile host -> reverse_proxy mapping
            if p.name == "Caddyfile":
                blocks = re.finditer(
                    r"^([a-zA-Z0-9.*,-]+(?:\s*,\s*[a-zA-Z0-9.*,-]+)*)\s*\{([^}]*)\}",
                    txt,
                    re.M,
                )
                for b in blocks:
                    host_expr = b.group(1).strip()
                    body = b.group(2)
                    upstreams = re.findall(r"reverse_proxy\s+([^\s\n{]+)", body)
                    if upstreams:
                        caddy_routes.append({
                            "file": rel_p,
                            "host": host_expr,
                            "upstreams": sorted(set(upstreams)),
                        })
                continue

            # Skip encrypted SOPS values
            if rel_p.endswith(".enc.yaml") or "sops:" in txt:
                continue

            # K8s Deployment / StatefulSet / CronJob / Ingress / HTTPRoute
            if any(k in txt for k in ("kind: Deployment", "kind: StatefulSet", "kind: CronJob", "kind: Ingress", "kind: Kustomization")):
                images = sorted(set(re.findall(r"image:\s*([^\s\"']+)", txt)))
                img_names = [_image_repo_name(img) for img in images]
                hosts = sorted(set(re.findall(r"(?:host:\s*|Host\(`)([a-zA-Z0-9.*-]+)", txt)))
                rel_low = rel_p.lower()
                matched_svcs = sorted(
                    s_rel
                    for s_rel, tokens in service_matchers
                    if any(tok in rel_low or any(tok in iname for iname in img_names) for tok in tokens)
                )
                for ms in matched_svcs:
                    linked_services.setdefault(ms, set()).add(rel_p)
                if images or hosts or matched_svcs:
                    k8s_workloads.append({
                        "file": rel_p,
                        "matched_services": matched_svcs,
                        "images": [img.split("@")[0] for img in images[:4]],
                        "hosts": hosts[:4],
                    })

        infra_reports.append({
            "repo": infra_rel,
            "caddy_routes": caddy_routes,
            "k8s_workloads": k8s_workloads,
            "linked_services": {k: sorted(v) for k, v in sorted(linked_services.items())},
        })

    return {"enabled": True, "repos": infra_reports}
