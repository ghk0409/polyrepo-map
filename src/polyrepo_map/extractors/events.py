"""Declarative async event / outbox extractor + auto-detected broker topics & queues (NestJS, Kafka, RabbitMQ, BullMQ)."""

from __future__ import annotations

import collections
import re
from pathlib import Path
from typing import Dict, List, Set

from polyrepo_map.config import SysmapConfig
from polyrepo_map.scanner import iter_source_files

BROKER_PATTERNS = [
    # (broker_name, role, file_exts, regex)
    ("NestJS Microservice", "consumer", (".ts",), re.compile(r"@(?:EventPattern|MessagePattern)\(\s*['\"]([a-zA-Z0-9_.:/-]+)['\"]")),
    ("NestJS Microservice", "producer", (".ts",), re.compile(r"\.(?:emit|send)\(\s*['\"]([a-zA-Z0-9_.:/-]+)['\"]")),
    ("Kafka", "consumer", (".java", ".kt"), re.compile(r"@KafkaListener\([^)]*topics\s*=\s*(?:\{\s*)?\"([a-zA-Z0-9_.:-]+)\"")),
    ("Kafka", "producer", (".java", ".kt"), re.compile(r"kafkaTemplate\.send\(\s*\"([a-zA-Z0-9_.:-]+)\"")),
    ("Kafka", "consumer", (".ts", ".js", ".py"), re.compile(r"consumer\.subscribe\(\s*(?:\{\s*topics?\s*:\s*\[?\s*)?['\"]([a-zA-Z0-9_.:-]+)['\"]")),
    ("Kafka", "producer", (".ts", ".js", ".py"), re.compile(r"producer\.send\(\s*(?:\{\s*topic\s*:\s*)?['\"]([a-zA-Z0-9_.:-]+)['\"]")),
    ("RabbitMQ", "consumer", (".java", ".kt"), re.compile(r"@RabbitListener\([^)]*queues\s*=\s*(?:\{\s*)?\"([a-zA-Z0-9_.:-]+)\"")),
    ("RabbitMQ", "consumer", (".ts", ".js", ".py"), re.compile(r"(?:consume|queue_declare|assertQueue)\(\s*['\"]([a-zA-Z0-9_.:-]+)['\"]")),
    ("RabbitMQ", "producer", (".ts", ".js", ".py"), re.compile(r"(?:sendToQueue|basic_publish)\([^)]*['\"]([a-zA-Z0-9_.:-]+)['\"]")),
    ("BullMQ", "consumer", (".ts", ".js"), re.compile(r"(?:@Processor|new\s+Worker)\(\s*['\"]([a-zA-Z0-9_.:-]+)['\"]")),
    ("BullMQ", "producer", (".ts", ".js"), re.compile(r"(?:@InjectQueue|new\s+Queue)\(\s*['\"]([a-zA-Z0-9_.:-]+)['\"]")),
]

IGNORED_EVENT_NAMES = {
    "error", "close", "open", "connect", "disconnect", "end", "finish", "data",
    "message", "ready", "drain", "exit", "SIGINT", "SIGTERM", "change", "click",
    "input", "submit", "load", "unload", "resize", "scroll", "keydown", "keyup",
    "ping", "pong", "timeout", "abort", "complete", "progress", "failed", "completed",
}


def _auto_detect_brokers(services: List[dict]) -> List[dict]:
    # Group by topic across frameworks so e.g. NestJS ClientKafka + Spring @KafkaListener match on the same topic
    found: Dict[str, dict] = collections.defaultdict(
        lambda: {"brokers": set(), "producers": set(), "consumers": set(), "prod_repos": set(), "cons_repos": set()}
    )

    for svc in services:
        if svc["is_frontend_only"]:
            continue
        repo: Path = svc["path"]
        rel = svc["rel"]
        for p in iter_source_files(repo, (".ts", ".js", ".py", ".java", ".kt"), include_tests=False):
            if p.name.endswith((".spec.ts", ".test.ts", ".d.ts")):
                continue
            txt = p.read_text("utf-8", "ignore")
            for broker, role, exts, rx in BROKER_PATTERNS:
                if p.suffix not in exts:
                    continue
                # Avoid generic EventEmitter.emit() false positives in non-NestJS files
                if broker == "NestJS Microservice" and role == "producer":
                    if "@nestjs/" not in txt and "ClientProxy" not in txt and "ClientKafka" not in txt and "ClientRMQ" not in txt:
                        continue
                # Avoid generic .consume() false positives in non-AMQP files
                if broker == "RabbitMQ" and p.suffix in (".ts", ".js", ".py"):
                    if not re.search(r"\b(amqplib|amqp|rabbitmq|pika|aio_pika|createChannel|basic_publish)\b", txt, re.I):
                        continue
                # Normalize NestJS Kafka/RMQ clients to concrete broker label when identifiable
                eff_broker = broker
                if broker == "NestJS Microservice":
                    if "ClientKafka" in txt or "Transport.KAFKA" in txt:
                        eff_broker = "Kafka"
                    elif "ClientRMQ" in txt or "Transport.RMQ" in txt:
                        eff_broker = "RabbitMQ"
                for m in rx.finditer(txt):
                    topic = m.group(1)
                    if len(topic) < 3 or topic in IGNORED_EVENT_NAMES or topic.startswith("/"):
                        continue
                    slot = found[topic]
                    slot["brokers"].add(eff_broker)
                    loc = f"`{rel}/{p.relative_to(repo)}`"
                    if role == "producer":
                        slot["producers"].add(loc)
                        slot["prod_repos"].add(rel)
                    else:
                        slot["consumers"].add(loc)
                        slot["cons_repos"].add(rel)

    rows = []
    for topic, slot in sorted(found.items()):
        if slot["consumers"] or len(slot["prod_repos"]) >= 1:
            rows.append({
                "broker": " / ".join(sorted(slot["brokers"])),
                "topic": topic,
                "producers": sorted(slot["producers"]),
                "consumers": sorted(slot["consumers"]),
                "prod_repos": sorted(slot["prod_repos"]),
                "cons_repos": sorted(slot["cons_repos"]),
                "matched": bool(slot["producers"] and slot["consumers"]),
            })
    return rows


def extract_events(cfg: SysmapConfig, services: List[dict]) -> dict:
    """Extract declarative event_rules + auto-detected broker topics/queues."""
    declarative: List[dict] = []

    for rule in cfg.event_rules:
        rule_name = rule.get("name", "Async Events")
        consumer_rel = rule.get("consumer_repo", "")
        handler_dir = rule.get("handler_dir", "")
        type_regex = re.compile(rule.get("event_type_regex", r'^EVENT_TYPE\s*=\s*["\']([^"\']+)["\']'), re.M)
        ver_regex = re.compile(rule.get("event_version_regex", r"^EVENT_VERSION\s*=\s*(\d+)"), re.M)
        registry_file_rel = rule.get("registry_file", "")
        dlq_marker = rule.get("dlq_register_marker", "dead_letter_finalizers.register")
        downstream_hints: Dict[str, str] = rule.get("downstream_hints", {})

        consumer_repo = cfg.workspace_root / consumer_rel
        consumers: List[dict] = []
        if consumer_repo.is_dir():
            scan_dir = consumer_repo / handler_dir if handler_dir else consumer_repo
            reg_txt = ""
            if registry_file_rel and (consumer_repo / registry_file_rel).is_file():
                reg_txt = (consumer_repo / registry_file_rel).read_text("utf-8", "ignore")

            for p in iter_source_files(consumer_repo, (".py",)):
                if p.name == "__init__.py" or not p.is_relative_to(scan_dir):
                    continue
                txt = p.read_text("utf-8", "ignore")
                et_m = type_regex.search(txt)
                if not et_m:
                    continue
                event_type = et_m.group(1)
                ev_m = ver_regex.search(txt)
                event_version = int(ev_m.group(1)) if ev_m else 1

                downstream = []
                for pat, label in downstream_hints.items():
                    if re.search(pat, txt, re.I):
                        downstream.append(label)
                if not downstream:
                    downstream.append("Internal / DB")

                dlq_registered = False
                if reg_txt and dlq_marker in reg_txt:
                    mod_rel = ".".join(p.relative_to(consumer_repo).with_suffix("").parts)
                    alias_m = re.search(
                        rf"from\s+{re.escape(mod_rel)}\s+import\s*\([^)]*EVENT_TYPE\s+as\s+(\w+)",
                        reg_txt,
                        re.S,
                    )
                    if alias_m:
                        alias = alias_m.group(1)
                        dlq_registered = bool(
                            re.search(rf"{re.escape(dlq_marker)}\([^)]*{re.escape(alias)}", reg_txt, re.S)
                        )

                consumers.append({
                    "event_type": event_type,
                    "event_version": event_version,
                    "handler_file": f"{consumer_rel}/{p.relative_to(consumer_repo)}",
                    "downstream": ", ".join(dict.fromkeys(downstream)),
                    "dlq": dlq_registered,
                    "producers": [],
                })

        known = {c["event_type"]: c for c in consumers}
        for svc in services:
            if svc["rel"] == consumer_rel:
                continue
            repo: Path = svc["path"]
            for p in iter_source_files(repo, (".py", ".ts", ".tsx", ".go", ".rs", ".java", ".kt"), include_tests=False):
                txt = p.read_text("utf-8", "ignore")
                for et, c in known.items():
                    if et in txt:
                        for i, ln in enumerate(txt.splitlines(), 1):
                            if et in ln and not ln.strip().startswith(("#", "//")):
                                loc = f"`{svc['rel']}/{p.relative_to(repo)}:{i}`"
                                if loc not in c["producers"]:
                                    c["producers"].append(loc)
                                break

        declarative.append({
            "name": rule_name,
            "description": rule.get("description", ""),
            "consumer_repo": consumer_rel,
            "consumers": consumers,
            "notes": rule.get("notes", []),
        })

    brokers = _auto_detect_brokers(services) if cfg.auto_detect_brokers else []
    return {
        "declarative": declarative,
        "brokers": brokers,
    }
