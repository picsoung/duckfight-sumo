"""Connect an isolated CPU runner to the Netlify competition portal."""

import argparse
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PART_SIZE = 3 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Credentials belong only to the configured portal origin.
        return None


class PortalClient:
    def __init__(self, origin, token, namespace="worker"):
        parsed = urllib.parse.urlparse(origin)
        if parsed.scheme != "https" and not (
            parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost")
        ):
            raise ValueError("Use HTTPS, or a loopback address for local development")
        if (
            parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
        ):
            raise ValueError("Provide the portal origin without a path or credentials")
        self.origin, self.token = origin.rstrip("/"), token.strip()
        if not re.fullmatch(r"worker|offline/[a-f0-9-]{36}", namespace):
            raise ValueError("Invalid portal API namespace")
        self.namespace = namespace
        if not self.token:
            raise ValueError("A runner credential is required")
        self.opener = urllib.request.build_opener(NoRedirect())

    def request(self, path, data=None, *, method=None, job_token=None, binary=False):
        headers = {"Authorization": f"Bearer {self.token}"}
        if job_token:
            headers["X-Job-Token"] = job_token
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
            headers["Content-Type"] = "application/json"
        elif isinstance(data, bytes):
            headers["Content-Type"] = "application/octet-stream"
        req = urllib.request.Request(
            f"{self.origin}/api/club/{self.namespace}/{path}",
            data=data,
            headers=headers,
            method=method or ("POST" if data is not None else "GET"),
        )
        try:
            with self.opener.open(req, timeout=25) as response:
                value = response.read()
            return value if binary else json.loads(value)
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read()).get("error", "Request rejected")
            except (ValueError, UnicodeError):
                message = "Request rejected"
            raise RuntimeError(f"Portal HTTP {error.code} on {path}: {message}") from None

    def download(self, job, policy_id, destination, expected=None):
        path = f"{job['id']}/policy/{policy_id}"
        meta = self.request(path, job_token=job["lease_token"])
        if not 0 < meta["size"] <= 32 * 1024 * 1024:
            raise ValueError("Policy size exceeds the published limit")
        if [p["part"] for p in meta["chunks"]] != list(range(meta["parts"])):
            raise ValueError("Policy chunk manifest is incomplete")
        digest, size = hashlib.sha256(), 0
        with destination.open("xb") as output:
            for part in meta["chunks"]:
                value = self.request(
                    f"{path}/{part['part']}", job_token=job["lease_token"], binary=True
                )
                if (
                    len(value) != part["size"]
                    or hashlib.sha256(value).hexdigest() != part["sha256"]
                ):
                    raise ValueError("Policy chunk checksum does not match")
                size += len(value)
                if size > meta["size"]:
                    raise ValueError("Policy is larger than its manifest")
                digest.update(value)
                output.write(value)
        if size != meta["size"] or (
            (expected or meta["sha256"]) and digest.hexdigest() != (expected or meta["sha256"])
        ):
            raise ValueError("Policy checksum does not match the locked fighter")

    def artifact(self, job, name, content):
        data = gzip.compress(content, mtime=0)
        if len(data) > 150 * 1024 * 1024:
            raise ValueError("Artifact exceeds the runner limit")
        self.request(
            f"{job['id']}/artifact/{name}/reserve",
            {
                "size": len(data),
                "parts": (len(data) + PART_SIZE - 1) // PART_SIZE,
                "sha256": hashlib.sha256(data).hexdigest(),
            },
            job_token=job["lease_token"],
        )
        for part, offset in enumerate(range(0, len(data), PART_SIZE)):
            self.request(
                f"{job['id']}/artifact/{name}/{part}",
                data[offset : offset + PART_SIZE],
                method="PUT",
                job_token=job["lease_token"],
            )
        self.request(f"{job['id']}/artifact/{name}/finalize", {}, job_token=job["lease_token"])


def sandbox_user():
    # Linux stage controllers may run as root. Submitted models must still
    # execute as an unprivileged container user, with writable job output.
    return (10001, 10001) if os.getuid() == 0 else (os.getuid(), os.getgid())


def prepare_sandbox_permissions(inputs, output):
    if os.getuid() == 0:
        uid, gid = sandbox_user()
        for path in [inputs, output, *inputs.iterdir()]:
            os.chown(path, uid, gid)


def sandbox_command(spec, inputs, output, image, name):
    uid, gid = sandbox_user()
    return [
        "docker",
        "run",
        "--rm",
        "--init",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "1g",
        "--cpus",
        "2",
        "--pids-limit",
        "128",
        "--user",
        f"{uid}:{gid}",
        "--tmpfs",
        "/tmp:rw,size=128m",
        "--mount",
        f"type=bind,src={inputs},dst=/inputs,readonly",
        "--mount",
        f"type=bind,src={output},dst=/outputs",
        image,
        "python",
        "-m",
        "duckfight.portal_task",
        f"/inputs/{spec.name}",
    ]


def execute(client, job, args):
    if not re.fullmatch(r"[a-f0-9-]{36}", job["id"]):
        raise ValueError("Invalid job ID")
    with tempfile.TemporaryDirectory(prefix="duckfight-portal-") as folder:
        root = Path(folder)
        inputs, output = root / "inputs", root / "outputs"
        inputs.mkdir()
        output.mkdir()
        if job["kind"] == "match":
            for side in ("a", "b"):
                entrant = job["spec"][side]
                client.download(
                    job, entrant["policy_id"], inputs / f"{side}.onnx", entrant["sha256"]
                )
        else:
            client.download(job, job["policy_id"], inputs / "a.onnx", job["spec"].get("sha256"))
        spec = inputs / "task.json"
        spec.write_text(json.dumps({"kind": job["kind"], "spec": job["spec"]}))
        name = f"duckfight-{job['id']}-{job['attempt']}"
        if args.trusted_local_process:
            command = [
                sys.executable,
                "-m",
                "duckfight.portal_task",
                str(spec),
                "--inputs",
                str(inputs),
                "--output",
                str(output),
            ]
        else:
            prepare_sandbox_permissions(inputs, output)
            command = sandbox_command(spec, inputs, output, args.image, name)
        rules = job["spec"].get("rules", {})
        timeout = (
            90
            if job["kind"] == "validation"
            else (rules.get("time_limit", 30) + 5) * rules.get("max_rounds", 5) + 180
        )
        seen_live, scene_uploaded = -1, False
        live_frames = []
        started, heartbeat, last_live = time.monotonic(), 0, 0
        with (root / "task.log").open("wb") as log:
            process = subprocess.Popen(command, stdout=log, stderr=log)
            try:
                while process.poll() is None:
                    elapsed = time.monotonic() - started
                    if elapsed > timeout:
                        raise TimeoutError("Runner exceeded the task wall-time limit")
                    if elapsed - heartbeat > 20:
                        client.request(f"{job['id']}/heartbeat", {}, job_token=job["lease_token"])
                        heartbeat = elapsed
                    scene = output / "match/scene.json"
                    if not scene_uploaded and scene.is_file():
                        client.artifact(job, "scene.json", scene.read_bytes())
                        scene_uploaded = True
                    live = output / "match/live.json"
                    if live.is_file():
                        state = json.loads(live.read_text())
                        if state["sequence"] > seen_live:
                            if state.get("poses"):
                                live_frames.append(
                                    {k: state.get(k) for k in ("round", "elapsed", "poses")}
                                )
                            seen_live = state["sequence"]
                        if elapsed - last_live >= 0.25:
                            client.request(
                                f"{job['id']}/live",
                                {**state, "frames": live_frames[-6:]},
                                job_token=job["lease_token"],
                            )
                            live_frames.clear()
                            last_live = elapsed
                    time.sleep(0.1)
                result_file = output / "result.json"
                if not result_file.is_file():
                    raise RuntimeError(
                        f"Task exited with code {process.returncode} without a result"
                    )
                result = json.loads(result_file.read_text())
                if result.get("result") and job["kind"] == "match":
                    match = output / "match"
                    if not scene_uploaded:
                        client.artifact(job, "scene.json", (match / "scene.json").read_bytes())
                    for file in sorted(match.glob("round-*.json")):
                        client.artifact(job, file.name, file.read_bytes())
                    client.artifact(job, "manifest.json", json.dumps(result["result"]).encode())
                    if (match / "live.json").is_file():
                        client.request(
                            f"{job['id']}/live",
                            json.loads((match / "live.json").read_text()),
                            job_token=job["lease_token"],
                        )
                client.request(f"{job['id']}/complete", result, job_token=job["lease_token"])
            except BaseException:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                raise
            finally:
                if not args.trusted_local_process:
                    subprocess.run(
                        ["docker", "rm", "-f", name],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--portal", required=True)
    p.add_argument(
        "--token-file", type=Path, help="Otherwise read CLUB_WORKER_TOKEN from the environment"
    )
    p.add_argument("--image", default="duckfight-runner:local")
    p.add_argument("--runner", default="cpu-runner")
    p.add_argument("--once", action="store_true")
    p.add_argument(
        "--trusted-local-process",
        action="store_true",
        help="Development only: execute trusted policies without Docker isolation",
    )
    args = p.parse_args()
    token = (
        args.token_file.read_text() if args.token_file else os.environ.get("CLUB_WORKER_TOKEN", "")
    )
    client = PortalClient(args.portal, token)
    while True:
        try:
            job = client.request("claim", {"runner": args.runner})["job"]
        except (RuntimeError, OSError, ValueError) as error:
            if args.once:
                raise
            print(
                json.dumps({"state": "portal_unreachable", "error": str(error)[:500]}), flush=True
            )
            time.sleep(3)
            continue
        if not job:
            if args.once:
                return
            time.sleep(3)
            continue
        print(json.dumps({"job": job["id"], "kind": job["kind"], "state": "started"}), flush=True)
        try:
            execute(client, job, args)
            print(json.dumps({"job": job["id"], "state": "completed"}), flush=True)
        except Exception as error:  # noqa: BLE001 - report isolated job failures, then continue the queue
            try:
                client.request(
                    f"{job['id']}/complete",
                    {"error": str(error)[:2000]},
                    job_token=job["lease_token"],
                )
            except (RuntimeError, OSError, ValueError) as report_error:
                print(
                    json.dumps(
                        {
                            "job": job["id"],
                            "report": "lease_lost_or_unreachable",
                            "error": str(report_error)[:500],
                        }
                    ),
                    flush=True,
                )
            print(
                json.dumps({"job": job["id"], "state": "failed", "error": str(error)[:2000]}),
                flush=True,
            )
            if args.once:
                raise SystemExit(1) from None
        if args.once:
            return


if __name__ == "__main__":
    main()
