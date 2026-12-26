#!/usr/bin/env -S uv run --project bokehforge --frozen python
"""Prepare, inspect, lock and finish a Synth grading batch without mixing technical and blind work."""

import argparse
import json
from pathlib import Path
import sys
from tempfile import mkdtemp

import review
from macro_views import REGIONS


CRITERIA = review.SCORING.criteria
VIEWS = {f"{i:03d}": f"views/{i:03d}.png" for i in range(1, review.VIEW_COUNT + 1)}
DETAIL = {f"detail:{k}": f"macro/{k}/+00.png" for k in REGIONS}
MOTION = {f"motion:{k}": f"macro/{k}/motion.mp4" for k in REGIONS}
EVIDENCE = {**VIEWS, **DETAIL, **MOTION}


def read(path):
    return json.loads(path.read_text())


def publish(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, allow_nan=False, indent=2) + "\n")
    temporary.replace(path)


def prepare(inputs, *, exhaustive=False, reuse_only=False, protocol=review):
    if not isinstance(inputs, list) or not inputs:
        raise ValueError("Expected an ordered nonempty array of path/prompt objects")
    root = Path(mkdtemp(prefix="asset-batch.", dir="/tmp"))
    packets = []
    for i, item in enumerate(inputs, 1):
        try:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"]:
                raise ValueError("Missing asset path")
            index = protocol.prepare_packet(Path(item["path"]), item.get("prompt"))
            packet = index["packets"][0]
        except (OSError, ValueError, RuntimeError) as exc:
            packet = {"error": str(exc)}
        packets.append(packet)
        if "error" in packet:
            publish(root / f"locked-{i}.json", {"error": packet["error"]})
    publish(root / "batch.json", dict(rubric=protocol.RUBRIC, packets=packets,
                                      exhaustive=exhaustive, reuse_only=reuse_only))
    return dict(directory=str(root), count=len(packets),
                inspect=[i for i, p in enumerate(packets, 1) if "error" not in p])


def required(packet, points, exhaustive, *, scoring=review.SCORING):
    if exhaustive or (points and scoring.technical_score(points) >= 90):
        return {"full"}
    check = packet.get("transition_check", "motion")
    needs = {f"{check}:{k}" for k, diag in packet["diagnostics"].items() if diag["transitions"]}
    if points:
        if points["macro_detail"] >= 85:
            needs.update(DETAIL)
        if points["optical_behavior"] >= 85:
            needs.update(MOTION)
            needs.update(packet.get("optical_checks", {}))
    return needs


def evidence(packet, ids):
    folder = Path(packet["packet"]).parent
    if "checks" in packet:
        names = (path for key in sorted(ids) for path in packet["checks"][key])
        return [str(folder / name) for name in dict.fromkeys(names)]
    if "full" in ids:
        names = ["overview.mp4", VIEWS["001"], VIEWS["064"], *DETAIL.values(), *MOTION.values(),
                 *(f"macro/{k}/strip.png" for k in REGIONS)]
    else:
        names = []
    names.extend(EVIDENCE[key] for key in sorted(ids & EVIDENCE.keys()))
    for key, path in packet.get("detail_checks", {}).items():
        if "full" in ids or key in ids:
            names.append(path)
    for key, files in packet.get("optical_checks", {}).items():
        if "full" in ids or key in ids:
            names.extend(files)
    return [str(folder / name) for name in dict.fromkeys(names)]


def inspect(packet, exhaustive):
    if "error" in packet:
        return {"error": packet["error"]}
    needs = required(packet, None, exhaustive)
    return dict(prompt=packet["prompt"], scale_m=packet.get("source_extent_m"),
                standard=packet["standard"], diagnostics=packet["diagnostics"],
                required=sorted(needs), additional=evidence(packet, needs))


def submit(root, i, packet, assessment, exhaustive, *, ensure=None, scoring=review.SCORING):
    """A diagnostic request is provisional. Only a complete response can lock."""
    if packet.get("rubric", review.RUBRIC) != scoring.rubric:
        raise ValueError("Mismatched review protocol")
    lock = root / f"locked-{i}.json"
    if lock.exists():
        raise ValueError("Assessment already locked")
    if not isinstance(assessment, dict) or not assessment.keys() <= {
        "points", "defects", "checked", "escalate", "error"
    }:
        raise ValueError("Expected points, defects, checked and escalate, or an error")
    if isinstance(assessment.get("error"), str) and assessment["error"].strip():
        publish(lock, {"error": assessment["error"]})
        return {"locked": i, "incomplete": True}
    points = assessment.get("points")
    if isinstance(points, list):
        points = dict(zip(scoring.criteria, points, strict=True))
    if not isinstance(points, dict):
        raise ValueError("Expected points in rubric order")
    defects = assessment.get("defects", [])
    checked = assessment.get("checked", [])
    requests = assessment.get("escalate", [])
    allowed = {"full", *EVIDENCE, *packet.get("optical_checks", {})}
    if "checks" in packet:
        allowed = set(packet["checks"])
    for ids in (checked, requests):
        if not isinstance(ids, list) or not all(isinstance(k, str) and k in allowed for k in ids):
            raise ValueError("Unknown evidence ID")
    full = "full" in checked
    review.validate_assessment(points, defects, full, scoring=scoring)
    pending = root / f"required-{i}.json"
    needs = required(packet, points, exhaustive, scoring=scoring) | set(requests)
    if pending.exists():
        needs.update(read(pending))
    # A full pass includes all macro inspections, but not every numbered view.
    done = set(checked)
    if full:
        done.update(packet.get("included_in_full", []))
        done.update([*DETAIL, *MOTION, *packet.get("optical_checks", {}), "001", "064"])
    missing = needs - done
    if missing:
        publish(pending, sorted(needs))
        if ensure:
            ensure(packet, missing)
        return dict(required=sorted(missing), additional=evidence(packet, missing))
    paths = [*packet["standard"], *evidence(packet, set(checked))]
    if any(not Path(path).is_file() or not Path(path).stat().st_size for path in paths):
        raise ValueError("Missing evidence. Restore it or submit an error")
    record = dict(points=points, defects=defects, full_inspection=full, checked=checked,
                  technical_fraction=str(scoring.technical_score(points)),
                  bounds=review.grade_bounds(points, full_inspection=full, scoring=scoring))
    publish(lock, record)
    return {"locked": i}


def reserve(packet, reuse_only, *, render_view=None):
    """Do not build or even open the pool for saved or in-flight trials."""
    sheet = Path(packet)
    private, lineup = review.trial_for_packet(sheet)
    if (not reuse_only and lineup is None and not (private / "ranking.json").exists()
            and not (private / "attempt.json").exists()):
        # Each invocation owns its packet directory. Keep the assignment and
        # the single attempt in the existing shared candidate store.
        path = sheet.parent.parent / "manifest.json"
        rows = read(path)
        options = {"render_view": render_view} if render_view else {}
        lineup = review.prepare_lineup(private.name, sheet.parent, review.packet_cache(), **options)
        rows[0]["lineup"] = str(lineup) if lineup else None
        publish(path, rows)
    if review.reserve_blind_trial(sheet, can_spawn=not reuse_only) is None:
        return str(lineup)
    return None


def advance(root, batch, reply=None, position=None, *, render_view=None, scoring=review.SCORING):
    """Return at most one new dispatch. Never expose a ranking before all locks."""
    if batch.get("preparing"):
        raise ValueError("Wait for all packets before advancing")
    if batch.get("rubric", review.RUBRIC) != scoring.rubric:
        raise ValueError("Mismatched review protocol")
    packets = batch["packets"]
    locks = [root / f"locked-{i}.json" for i in range(1, len(packets) + 1)]
    outstanding = [i for i, path in enumerate(locks, 1) if not path.exists()]
    if outstanding:
        raise ValueError(f"Awaiting technical assessments {outstanding}")
    pending = root / "pending.json"
    if pending.exists():
        if reply is None:
            raise ValueError("Trial already dispatched. Use reply or fail, never dispatch it twice")
        i = read(pending)
        if position != i:
            raise ValueError(f"Waiting for the original selector at position {i}")
        try:
            review.save_blind_ranking(packets[i-1]["packet"], reply or None)
        except (ValueError, OSError) as exc:
            publish(root / f"result-{i}.json", {"final": -1, "error": str(exc)})
        pending.unlink()
    elif reply is not None:
        raise ValueError("No pending selector")
    results = []
    for i, (packet, lock) in enumerate(zip(packets, locks, strict=True), 1):
        result_path = root / f"result-{i}.json"
        assessment = read(lock)
        if not result_path.exists():
            try:
                if "error" in assessment:
                    raise ValueError(assessment["error"])
                low, high = assessment["bounds"]
                if low != high or batch["exhaustive"]:
                    options = {"render_view": render_view} if render_view else {}
                    lineup = reserve(packet["packet"], batch["reuse_only"], **options)
                    if lineup:
                        publish(pending, i)
                        return {"dispatch": lineup, "position": i}
                result = review.final_grade(packet["packet"], assessment["points"], assessment["defects"],
                                            full_inspection=assessment["full_inspection"],
                                            exhaustive=batch["exhaustive"], scoring=scoring)
            except (OSError, ValueError, RuntimeError) as exc:
                result = {"final": -1, "error": str(exc)}
            publish(result_path, result)
        results.append({**assessment, **read(result_path), "position": i, "packet": packet.get("packet"),
                        "prompt": packet.get("prompt"), "rubric": batch.get("rubric", review.RUBRIC)})
    publish(root / "results.json", results)
    return dict(grades=[r["final"] for r in results], report=str(root / "results.json"))


def main(protocol=review):
    parser = argparse.ArgumentParser(description=protocol.__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("prepare", help="Prepare an ordered JSON list of path/prompt pairs")
    create.add_argument("inputs", type=Path)
    create.add_argument("--reuse-only", action="store_true", help="Never authorize a new selector")
    create.add_argument("--exhaustive", action="store_true", help="Full inspection and blind statistics for every grade")
    for name, help_text in (("inspect", "Get one asset's standard evidence"),
                            ("submit", "Read one assessment from stdin and request more evidence or lock"),
                            ("advance", "Resolve grades up to the next required selector"),
                            ("reply", "Read the unedited selector reply from stdin and advance"),
                            ("fail", "Close a failed dispatch and advance")):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("directory", type=Path)
        if name == "submit" and hasattr(protocol, "next_inspection"):
            command.add_argument("--next", action="store_true", help="Return the next inspection after locking")
        if name in ("inspect", "submit", "reply", "fail"):
            command.add_argument("position", type=int)
    args = parser.parse_args()
    if args.command == "prepare":
        result = prepare(read(args.inputs), exhaustive=args.exhaustive, reuse_only=args.reuse_only,
                         protocol=protocol)
    else:
        root = args.directory
        if args.command in ("inspect", "submit") and hasattr(protocol, "wait_packet"):
            protocol.wait_packet(root, args.position)
        batch = read(root / "batch.json")
        if batch["rubric"] != protocol.RUBRIC:
            parser.error("Prepare a batch with the current rubric")
        with review.exclusive(root / "batch.lock"):
            if args.command in ("inspect", "submit"):
                i = args.position
                if not 1 <= i <= len(batch["packets"]):
                    parser.error("Invalid position")
                packet = batch["packets"][i-1]
                if args.command == "inspect":
                    result = inspect(packet, batch["exhaustive"])
                    if "required" in result and hasattr(protocol, "ensure"):
                        protocol.ensure(packet, set(result["required"]))
                else:
                    result = submit(root, i, packet, json.load(sys.stdin), batch["exhaustive"],
                                    ensure=getattr(protocol, "ensure", None), scoring=protocol.SCORING)
            else:
                reply = sys.stdin.read() if args.command == "reply" else "" if args.command == "fail" else None
                result = advance(root, batch, reply, getattr(args, "position", None),
                                 render_view=getattr(protocol, "render_view", None), scoring=protocol.SCORING)
        if getattr(args, "next", False) and "locked" in result:
            result["next"] = protocol.next_inspection(root, args.position + 1)
    print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
