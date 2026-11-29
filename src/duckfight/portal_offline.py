"""Private, resumable offline competition kit. Physics stays in the existing sandbox."""

import argparse
import contextlib
import datetime
import fcntl
import gzip
import hashlib
import hmac
import json
import os
import re
import subprocess
import tempfile
import urllib.request
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace

from .portal_worker import PART_SIZE, PortalClient, execute

ZERO = "0" * 64
UUID = re.compile(r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}")
NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,99}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def write(path, data):
    """Atomic private writes keep interrupted transfers and journal entries resumable."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        temporary.write(data)
        temporary.flush()
        os.fsync(temporary.fileno())
        staged = Path(temporary.name)
    os.replace(staged, path)


def write_json(path, value):
    write(path, encode(value))


def seed_for(game_id, base, attempt):
    return (
        int.from_bytes(hashlib.sha256(f"{game_id}:{base}:{attempt}".encode()).digest()[:4], "big")
        & 0x7FFFFFFF
    )


def access_data(path):
    access = json.loads(path.read_text())
    if (
        not UUID.fullmatch(access["session_id"])
        or digest(access["manifest_text"].encode()) != access["manifest_hash"]
    ):
        raise ValueError("Offline manifest checksum does not match")
    manifest = json.loads(access["manifest_text"])
    if manifest["schema_version"] != 1 or manifest["session_id"] != access["session_id"]:
        raise ValueError("Invalid offline kit")
    if not re.fullmatch(r"[a-f0-9]{64}", access["token"]):
        raise ValueError("Invalid offline operator credential")
    return access, manifest


def transport(access):
    return PortalClient(access["portal"], access["token"], f"offline/{access['session_id']}")


def download(access_file, root):
    access, manifest = access_data(access_file)
    if root.exists() and not (root / "access.json").exists():
        raise ValueError("Choose a new kit directory, or resume an existing downloaded kit")
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    root.chmod(0o700)
    saved = root / "access.json"
    if saved.exists() and saved.read_bytes() != encode(access):
        raise ValueError("This directory belongs to a different offline kit")
    write_json(saved, access)
    client = transport(access)
    client.request("status")  # Reject revoked sessions before downloading private weights.
    for policy in manifest["policies"]:
        if not UUID.fullmatch(policy["id"]) or not 0 < policy["size"] <= 32 * 1024 * 1024:
            raise ValueError("Invalid model manifest")
        target = root / "policies" / f"{policy['id']}.onnx"
        if (
            target.exists()
            and not target.is_symlink()
            and digest(target.read_bytes()) == policy["sha256"]
        ):
            continue
        parts = []
        for number, chunk in enumerate(policy["chunks"]):
            if chunk["part"] != number or not 0 < chunk["size"] <= PART_SIZE:
                raise ValueError("Invalid model part manifest")
            data = client.request(f"policies/{policy['id']}/{number}", binary=True)
            if len(data) != chunk["size"] or digest(data) != chunk["sha256"]:
                raise ValueError("Downloaded model part failed its checksum")
            parts.append(data)
        data = b"".join(parts)
        if len(data) != policy["size"] or digest(data) != policy["sha256"]:
            raise ValueError("Downloaded model does not match the locked fighter")
        write(target, data)
    assets = manifest["arena_assets"]
    public = PortalClient(assets["origin"], "unused-public-assets")
    if digest(encode(assets["files"])) != assets["bundle_hash"]:
        raise ValueError("Arena asset manifest checksum failed")
    for asset in assets["files"]:
        relative = Path(asset["path"])
        if relative.is_absolute() or ".." in relative.parts or relative.parts[0] != "arena-demo":
            raise ValueError("Invalid arena asset path")
        target = root / "web" / relative
        if (
            target.exists()
            and not target.is_symlink()
            and digest(target.read_bytes()) == asset["sha256"]
        ):
            continue
        # Public assets never receive a model or account credential.
        request = urllib.request.Request(
            f"{public.origin}/arena-kit/{assets['bundle_hash']}/{asset['path']}"
        )
        with public.opener.open(request, timeout=25) as response:
            data = response.read(asset["size"] + 1)
        if len(data) != asset["size"] or digest(data) != asset["sha256"]:
            raise ValueError("Arena asset no longer matches this exported kit")
        write(target, data)
    write_json(root / "download-complete.json", {"manifest_hash": access["manifest_hash"]})
    return {
        "downloaded": len(manifest["policies"]),
        "arena_assets": len(assets["files"]),
        "directory": str(root),
    }


class Kit:
    def __init__(self, root):
        self.root = root.resolve()
        self.access, self.manifest = access_data(self.root / "access.json")
        if (
            json.loads((self.root / "download-complete.json").read_text())["manifest_hash"]
            != self.access["manifest_hash"]
        ):
            raise ValueError("Finish downloading the offline kit first")
        self.pending = self.root / "pending.json"

    @contextlib.contextmanager
    def lock(self):
        with (self.root / "operator.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError("Another offline operator command is running") from None
            try:
                yield
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def journal(self):
        previous, records = ZERO, []
        for directory in sorted((self.root / "records").glob("*")):
            if not re.fullmatch(r"[0-9]{6}", directory.name):
                continue
            envelope = json.loads((directory / "record.json").read_text())
            payload = envelope["payload"].encode()
            if not hmac.compare_digest(
                hmac.new(self.access["token"].encode(), payload, "sha256").hexdigest(),
                envelope["signature"],
            ):
                raise ValueError("Offline journal signature failed")
            record = json.loads(payload)
            if (
                record["sequence"] != len(records) + 1
                or record["previous_hash"] != previous
                or record["manifest_hash"] != self.access["manifest_hash"]
            ):
                raise ValueError("Offline journal order or kit identity changed")
            previous = digest(payload)
            records.append((record, envelope, directory, previous))
        return records

    def games(self):
        games = {g["id"]: dict(g) for g in self.manifest["games"]}
        for record, _, _, _ in self.journal():
            game = games[record["game_id"]]
            if [game["a_entry"], game["b_entry"]] != record["entrants"] or game["status"] not in (
                "ready",
                "void",
            ):
                raise ValueError("Offline journal conflicts with its bracket")
            decision, result = record["decision"], record.get("result")
            game["status"], game["result"] = "complete", result
            if decision["type"] == "void":
                game["status"] = "void"
                game["result"] = {"error": record.get("error") or decision["reason"]}
                continue
            if decision["type"] == "forfeit":
                winner = next(e for e in record["entrants"] if e != decision["losing_entry"])
                game["result"] = {
                    "method": "forfeit",
                    "winner": record["entrants"].index(winner),
                    "score": None,
                    "reason": decision["reason"],
                }
            elif decision["type"] == "tiebreak":
                winner = decision["winner_entry"]
            else:
                winner = record["entrants"][result["winner"]]
            game["winner_entry"] = winner
            parent = next(
                (
                    g
                    for g in games.values()
                    if g["round"] == game["round"] + 1 and g["slot"] == game["slot"] // 2
                ),
                None,
            )
            if parent:
                parent["a_entry" if game["slot"] % 2 == 0 else "b_entry"] = winner
                if parent["a_entry"] and parent["b_entry"]:
                    parent["status"] = "ready"
        return games

    def spec(self, game, attempt):
        entrants = [
            next(e["locked"] for e in self.manifest["entries"] if e["id"] == entry)
            for entry in (game["a_entry"], game["b_entry"])
        ]
        d = self.manifest["division"]
        return {
            "game_id": game["id"],
            "a": entrants[0],
            "b": entrants[1],
            "names": [e["name"] for e in entrants],
            "rules": d["rules"],
            "rules_hash": d["rules_hash"],
            "theme": d["theme"],
            "seed": seed_for(game["id"], game["offline_seed"], attempt),
            "realtime": True,
        }

    def begin(self, game_id):
        if self.pending.exists():
            raise ValueError(
                "Review the pending attempt: accept it, record its tie-break, or void it"
            )
        game = self.games().get(game_id)
        if (
            not game
            or game["status"] not in ("ready", "void")
            or not game["a_entry"]
            or not game["b_entry"]
        ):
            raise ValueError("Choose a ready game from the offline bracket")
        attempt = 1 + sum(r[0]["game_id"] == game_id for r in self.journal())
        value = {
            "game_id": game_id,
            "attempt": attempt,
            "entrants": [game["a_entry"], game["b_entry"]],
            "spec": self.spec(game, attempt),
            "state": "running",
        }
        write_json(self.pending, value)
        return value

    def run(self, game_id, image, trusted=False):
        with self.lock():
            pending = self.begin(game_id)
            pending["sandbox"] = not trusted
            write_json(self.pending, pending)
            client = LocalRunner(self)
            job = {
                "id": game_id,
                "attempt": pending["attempt"],
                "kind": "match",
                "spec": pending["spec"],
                "lease_token": "unused-local-lease",
            }
            try:
                execute(client, job, SimpleNamespace(image=image, trusted_local_process=trusted))
            except BaseException as error:
                value = json.loads(self.pending.read_text())
                value.update(
                    state="review", error=str(error)[:2000] or "Operator interrupted the runner"
                )
                write_json(self.pending, value)
                raise
            return json.loads(self.pending.read_text())

    def seal(self, decision):
        pending = json.loads(self.pending.read_text())
        journal = self.journal()
        # Recover a crash after the atomic record-directory rename.
        if (
            journal
            and journal[-1][0]["game_id"] == pending["game_id"]
            and journal[-1][0]["attempt"] == pending["attempt"]
        ):
            self.pending.unlink()
            return journal[-1][0]
        result = pending.get("result")
        if decision["type"] in ("confirm", "tiebreak"):
            if pending["state"] != "review" or not result or result.get("status") != "complete":
                raise ValueError("This attempt has no complete simulator result")
            if result["seed"] != pending["spec"]["seed"] or [
                p["sha256"] for p in result["policies"]
            ] != [pending["spec"][side]["sha256"] for side in ("a", "b")]:
                raise ValueError("The result does not match its locked inputs")
            if result["winner"] is None:
                if (
                    decision["type"] != "tiebreak"
                    or decision.get("winner_entry") not in pending["entrants"]
                ):
                    raise ValueError(
                        "A draw needs the published tie-break procedure and its recorded winner"
                    )
            elif decision["type"] != "confirm":
                raise ValueError("Do not replace a simulator win with a tie-break")
        if (
            decision["type"] in ("void", "forfeit", "tiebreak")
            and len((decision.get("reason") or "").strip()) < 10
        ):
            raise ValueError("Record an organizer reason of at least ten characters")
        if (
            decision["type"] == "forfeit"
            and decision.get("losing_entry") not in pending["entrants"]
        ):
            raise ValueError("Choose the forfeiting participant of this game")
        files = []
        staged = self.root / "pending-artifacts"
        staged.mkdir(exist_ok=True, mode=0o700)
        for file in sorted(staged.glob("*.gz")):
            data = file.read_bytes()
            files.append(
                {
                    "name": file.name[:-3],
                    "size": len(data),
                    "parts": (len(data) + PART_SIZE - 1) // PART_SIZE,
                    "sha256": digest(data),
                    "chunks": [
                        digest(data[i : i + PART_SIZE]) for i in range(0, len(data), PART_SIZE)
                    ],
                }
            )
        record = {
            "schema_version": 1,
            "session_id": self.access["session_id"],
            "manifest_hash": self.access["manifest_hash"],
            "sequence": len(journal) + 1,
            "previous_hash": journal[-1][3] if journal else ZERO,
            "game_id": pending["game_id"],
            "entrants": pending["entrants"],
            "attempt": pending["attempt"],
            "seed": pending["spec"]["seed"],
            "result": result,
            "error": pending.get("error"),
            "decision": decision,
            "artifacts": files,
            "finished_at": datetime.datetime.now(datetime.UTC).isoformat(),
        }
        payload = encode(record).decode()
        envelope = {
            "payload": payload,
            "signature": hmac.new(
                self.access["token"].encode(), payload.encode(), "sha256"
            ).hexdigest(),
        }
        write_json(staged / "record.json", envelope)
        destination = self.root / "records" / f"{record['sequence']:06d}"
        destination.parent.mkdir(exist_ok=True, mode=0o700)
        os.rename(staged, destination)
        self.pending.unlink()
        return record

    def accept(self, winner_entry=None, reason=None):
        with self.lock():
            return self.seal(
                {"type": "tiebreak", "winner_entry": winner_entry, "reason": reason}
                if winner_entry
                else {"type": "confirm"}
            )

    def void(self, reason):
        with self.lock():
            pending = json.loads(self.pending.read_text())
            if pending["state"] == "running" and pending.get("sandbox"):
                # The file lock proves the original controller has stopped.
                subprocess.run(
                    ["docker", "rm", "-f", f"duckfight-{pending['game_id']}-{pending['attempt']}"],
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
            return self.seal({"type": "void", "reason": reason})

    def forfeit(self, game_id, losing_entry, reason):
        with self.lock():
            game = self.games().get(game_id)
            if (
                not game
                or losing_entry not in (game["a_entry"], game["b_entry"])
                or len(reason.strip()) < 10
            ):
                raise ValueError(
                    "Choose a participant and record a forfeit reason of at least ten characters"
                )
            self.begin(game_id)
            return self.seal({"type": "forfeit", "losing_entry": losing_entry, "reason": reason})

    def sync(self):
        with self.lock():
            client, records = transport(self.access), self.journal()
            existing = {r["sequence"]: r for r in client.request("status")["records"]}
            for record, envelope, directory, sha in records:
                number = record["sequence"]
                if number in existing:
                    if existing[number]["digest"] != sha:
                        raise ValueError("The portal has a different result at this sequence")
                    if existing[number]["ready"]:
                        continue
                client.request(f"records/{number}", envelope, method="PUT")
                for file in record["artifacts"]:
                    data = (directory / f"{file['name']}.gz").read_bytes()
                    if digest(data) != file["sha256"]:
                        raise ValueError("A local replay changed after its result was signed")
                    for part, start in enumerate(range(0, len(data), PART_SIZE)):
                        client.request(
                            f"records/{number}/artifact/{file['name']}/{part}",
                            data[start : start + PART_SIZE],
                            method="PUT",
                        )
                client.request(f"records/{number}/finalize", {})
            return {
                "staged_records": len(records),
                "admin_review": f"{self.access['portal']}/club?division={self.manifest['division']['id']}",
            }


class LocalRunner:
    """The controller owns the signing key. Containers see only two model files."""

    def __init__(self, kit):
        self.kit = kit

    def download(self, job, policy_id, destination, expected):
        if not UUID.fullmatch(policy_id):
            raise ValueError("Invalid model ID")
        source = self.kit.root / "policies" / f"{policy_id}.onnx"
        if source.is_symlink():
            raise ValueError("Offline models must be regular files")
        data = source.read_bytes()
        if len(data) > 32 * 1024 * 1024 or digest(data) != expected:
            raise ValueError("Offline policy changed after field lock")
        with destination.open("xb") as output:
            output.write(data)

    def artifact(self, job, name, content):
        if not NAME.fullmatch(name):
            raise ValueError("Invalid artifact name")
        data = gzip.compress(content, mtime=0)
        if len(data) > 150 * 1024 * 1024:
            raise ValueError("Artifact exceeds the runner limit")
        write(self.kit.root / "pending-artifacts" / f"{name}.gz", data)

    def request(self, path, data=None, **kwargs):
        if path.endswith("/live"):
            write_json(
                self.kit.root / "display" / f"{path.split('/')[0]}.json",
                {
                    **data,
                    "job_id": path.split("/")[0],
                    "attempt": json.loads(self.kit.pending.read_text())["attempt"],
                    "live_at": datetime.datetime.now(datetime.UTC).isoformat(),
                },
            )
        elif path.endswith("/complete"):
            value = json.loads(self.kit.pending.read_text())
            value.update(data, state="review")
            write_json(self.kit.pending, value)
        return {"ok": True}


def create_app(root):
    """Loopback-only, read-only stage display; credentials and models are not routes."""
    from fastapi import FastAPI, HTTPException
    from fastapi.responses import RedirectResponse, Response
    from fastapi.staticfiles import StaticFiles

    kit = Kit(root)
    app = FastAPI(title="DuckFightClub offline stage")

    @lru_cache(maxsize=64)
    def pending_metadata(path, modified, size):
        data = path.read_bytes()
        return {
            "name": path.name[:-3],
            "size": len(data),
            "parts": (len(data) + PART_SIZE - 1) // PART_SIZE,
            "chunks": [digest(data[i : i + PART_SIZE]) for i in range(0, len(data), PART_SIZE)],
        }

    def game_data(game_id):
        game = kit.games().get(game_id)
        if not game:
            raise HTTPException(404, "Game not found")
        entries = {e["id"]: e["locked"] for e in kit.manifest["entries"]}
        pending = json.loads(kit.pending.read_text()) if kit.pending.exists() else None
        directory, result, status, file_manifests = None, game.get("result"), game["status"], []
        if pending and pending["game_id"] == game_id:
            directory, result = kit.root / "pending-artifacts", pending.get("result")
            status = "running" if pending["state"] == "running" else "review"
            if directory.exists():
                file_manifests = [
                    pending_metadata(file, file.stat().st_mtime_ns, file.stat().st_size)
                    for file in sorted(directory.glob("*.gz"))
                ]
        else:
            saved = next(
                (item for item in reversed(kit.journal()) if item[0]["game_id"] == game_id), None
            )
            if saved:
                directory = saved[2]
                file_manifests = saved[0]["artifacts"]
        artifacts = []
        for file in file_manifests:
            for part in range(file["parts"]):
                artifacts.append(
                    {
                        "name": file["name"],
                        "part": part,
                        "size": min(PART_SIZE, file["size"] - part * PART_SIZE),
                        "sha256": file["chunks"][part],
                    }
                )
        live_path = kit.root / "display" / f"{game_id}.json"
        live = json.loads(live_path.read_text()) if live_path.exists() else None
        return {
            "id": game_id,
            "status": status,
            "names": [
                entries.get(e, {}).get("name", "To be decided")
                for e in (game["a_entry"], game["b_entry"])
            ],
            "rules": kit.manifest["division"]["rules"],
            "theme": kit.manifest["division"]["theme"],
            "result": result,
            "artifacts": artifacts,
            "live": live,
            "live_at": live.get("live_at") if live else None,
        }, directory

    @app.get("/api/club/public/game/{game_id}")
    def game(game_id: str):
        return game_data(game_id)[0]

    @app.get("/api/club/public/game/{game_id}/artifact/{name}/{part}")
    def artifact(game_id: str, name: str, part: int):
        info, directory = game_data(game_id)
        if not directory or not any(
            p["name"] == name and p["part"] == part for p in info["artifacts"]
        ):
            raise HTTPException(404, "Replay part not found")
        with (directory / f"{name}.gz").open("rb") as file:
            file.seek(part * PART_SIZE)
            return Response(file.read(PART_SIZE), media_type="application/octet-stream")

    @app.get("/")
    @app.get("/club")
    def index():
        pending = json.loads(kit.pending.read_text()) if kit.pending.exists() else None
        current = (
            pending["game_id"]
            if pending
            else next(g["id"] for g in kit.games().values() if g["a_entry"] and g["b_entry"])
        )
        return RedirectResponse(f"/arena-demo/live.html?game={current}")

    app.mount(
        "/arena-demo", StaticFiles(directory=kit.root / "web/arena-demo"), name="offline-arena"
    )
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    grab = commands.add_parser(
        "download", help="Download a private kit while the network is available"
    )
    grab.add_argument("access", type=Path)
    grab.add_argument("--output", type=Path, required=True)
    for name in ("status", "run", "accept", "void", "forfeit", "sync", "serve"):
        command = commands.add_parser(name)
        command.add_argument("kit", type=Path)
        if name in ("run", "forfeit"):
            command.add_argument("game")
        if name == "run":
            command.add_argument("--image", default="duckfight-runner:local")
            command.add_argument(
                "--trusted-local-process",
                action="store_true",
                help="Development only: bundled trusted reference policies",
            )
        if name == "accept":
            command.add_argument("--winner-entry")
            command.add_argument("--reason")
        if name in ("void", "forfeit"):
            command.add_argument("--reason", required=True)
        if name == "forfeit":
            command.add_argument("--losing-entry", required=True)
        if name == "serve":
            command.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    try:
        if args.command == "download":
            output = download(args.access, args.output.resolve())
        else:
            kit = Kit(args.kit)
            if args.command == "status":
                output = {
                    "session_id": kit.access["session_id"],
                    "games": list(kit.games().values()),
                    "pending": json.loads(kit.pending.read_text())
                    if kit.pending.exists()
                    else None,
                }
            elif args.command == "run":
                pending = kit.run(args.game, args.image, args.trusted_local_process)
                output = {
                    "game": args.game,
                    "state": "review",
                    "result": pending.get("result"),
                    "error": pending.get("error"),
                }
            elif args.command == "accept":
                output = kit.accept(args.winner_entry, args.reason)
            elif args.command == "void":
                output = kit.void(args.reason)
            elif args.command == "forfeit":
                output = kit.forfeit(args.game, args.losing_entry, args.reason)
            elif args.command == "sync":
                output = kit.sync()
            else:
                import uvicorn

                uvicorn.run(create_app(args.kit), host="127.0.0.1", port=args.port)
                return
        print(json.dumps(output, indent=2))
    except (ValueError, OSError, RuntimeError, KeyError) as error:
        parser.exit(1, f"Offline operation failed: {error}\n")


if __name__ == "__main__":
    main()
