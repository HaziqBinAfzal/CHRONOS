"""Investigate performance regressions in trusted local Git repositories."""

import argparse
import json
import os
import subprocess
import sys
import tempfile

from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.engines.regression.engine import compare


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args],
        text=True,
        timeout=120
    ).strip()


def save(path, data):
    path.write_text(
        json.dumps(data, indent=2) + "\n"
    )


def measure(repo, image):

    commit = git(repo, "rev-parse", "HEAD")

    if not (repo / "applications/reference/engine.py").is_file():
        raise RuntimeError("Unsupported application layout")

    output = subprocess.check_output(
        [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", "512m",
            "--memory-swap", "512m",
            "--cpus", "1",
            "--pids-limit", "64",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges:true",
            "--mount",
            f"type=bind,src={repo / 'applications'},"
            "dst=/app/applications,readonly",
            image,
            "--sizes", "10000",
            "--repetitions", "40",
            "--warmups", "5"
        ],
        text=True,
        timeout=180
    )

    report = json.loads(output)

    report["provenance"] = {
        "commit": commit,
        "working_tree_clean": True,
        "image_id": image,
        "cpu_limit": 1,
        "memory_limit_mib": 512,
        "network": "none"
    }

    return report


def classify(repo, context):

    commit = git(repo, "rev-parse", "HEAD")

    directory = Path(context["directory"])

    for attempt in range(1, 4):

        candidate = measure(repo, context["image"])

        result = compare(
            context["baseline"],
            candidate,
            context["policy"]
        )

        result["commit"] = commit
        result["attempt"] = attempt

        save(
            directory / f"{commit}-{attempt}-benchmark.json",
            candidate
        )

        save(
            directory / f"{commit}-{attempt}-decision.json",
            result
        )

        status = result["status"]

        print(
            f"[INVESTIGATION] {commit[:12]} "
            f"attempt={attempt} decision={status}",
            flush=True
        )

        if status == "passed":
            return 0

        if status == "regression-detected":
            return 1

    # Git bisect uses exit 125 for unclassifiable revisions.
    return 125


def probe():

    context = json.loads(
        Path(os.environ["CHRONOS_CONTEXT"]).read_text()
    )

    try:
        return classify(Path.cwd(), context)

    except Exception as error:

        print(
            "[INVESTIGATION ERROR]", str(error),
            file=sys.stderr
        )

        # Abort bisect on infrastructure errors.
        return 128


def investigate(repository, good, bad, directory):

    repository = repository.resolve()
    directory = directory.resolve()

    directory.mkdir(parents=True, exist_ok=False)

    good = git(
        repository, "rev-parse", "--verify",
        good + "^{commit}"
    )

    bad = git(
        repository, "rev-parse", "--verify",
        bad + "^{commit}"
    )

    subprocess.run(
        [
            "git", "-C", str(repository),
            "merge-base", "--is-ancestor", good, bad
        ],
        check=True
    )

    if good == bad:
        raise ValueError("Good and bad commits must differ")

    # Restrict the first implementation to linear history.
    merges = git(
        repository, "rev-list", "--merges",
        f"{good}..{bad}"
    )

    if merges:
        raise ValueError(
            "Merge histories are not supported in this version"
        )

    policy = json.loads(
        (ROOT / "config/regression-policy.json").read_text()
    )

    subprocess.run(
        [
            "docker", "build",
            "-f",
            "infrastructure/docker/benchmark.Dockerfile",
            "-t", "chronos-investigation:harness",
            "."
        ],
        cwd=ROOT,
        check=True,
        timeout=300
    )

    image = subprocess.check_output(
        [
            "docker", "image", "inspect",
            "chronos-investigation:harness",
            "--format", "{{.Id}}"
        ],
        text=True
    ).strip()

    with tempfile.TemporaryDirectory() as temporary:

        clone = Path(temporary) / "repository"

        subprocess.run(
            [
                "git", "clone", "--quiet",
                "--no-local", str(repository), str(clone)
            ],
            check=True,
            timeout=120
        )

        git(clone, "checkout", "--detach", good)

        baseline = None

        for _ in range(3):

            report = measure(clone, image)

            if all(
                result["latency"][
                    "coefficient_of_variation_pct"
                ] <= policy["maximum_variability_pct"]
                for result in report["results"]
            ):
                baseline = report
                break

        if baseline is None:
            raise RuntimeError(
                "Unable to establish a stable baseline"
            )

        save(directory / "baseline.json", baseline)

        context = {
            "directory": str(directory),
            "image": image,
            "baseline": baseline,
            "policy": policy
        }

        context_path = directory / "context.json"
        save(context_path, context)

        env = os.environ.copy()
        env["CHRONOS_CONTEXT"] = str(context_path)

        if classify(clone, context) != 0:
            raise RuntimeError("Good endpoint not reproducible")

        git(clone, "checkout", "--detach", bad)

        if classify(clone, context) != 1:
            raise RuntimeError("Bad endpoint not reproducible")

        git(clone, "bisect", "start", bad, good)

        try:

            result = subprocess.run(
                [
                    "git", "-C", str(clone),
                    "bisect", "run",
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--probe"
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=900
            )

            output = result.stdout + "\n" + result.stderr

            print(output)

            (directory / "bisect-output.txt").write_text(
                output
            )

            (directory / "bisect-log.txt").write_text(
                git(clone, "bisect", "log") + "\n"
            )

            if result.returncode != 0:
                raise RuntimeError(
                    "Bisect could not uniquely identify a commit"
                )

            culprit = git(
                clone, "rev-parse", "refs/bisect/bad"
            )

            parent = git(
                clone, "rev-parse", culprit + "^"
            )

            # Independently recheck the discovered boundary.
            git(clone, "checkout", "--detach", parent)

            if classify(clone, context) != 0:
                raise RuntimeError(
                    "Predecessor could not be confirmed good"
                )

            git(clone, "checkout", "--detach", culprit)

            if classify(clone, context) != 1:
                raise RuntimeError(
                    "Suspected commit could not be confirmed bad"
                )

            report = {
                "schema_version": 1,
                "engine": "commit-investigation",
                "status": "identified",
                "timestamp": datetime.now(
                    timezone.utc
                ).isoformat(),
                "known_good": good,
                "known_bad": bad,
                "first_bad_commit": culprit,
                "confirmed_good_parent": parent,
                "commit_subject": git(
                    clone, "show", "-s",
                    "--format=%s", culprit
                ),
                "changed_files": git(
                    clone, "diff", "--name-only",
                    parent, culprit
                ).splitlines(),
                "verification": {
                    "predecessor": "passed",
                    "suspected_commit": "regression-detected"
                }
            }

            save(directory / "investigation.json", report)

            print(json.dumps(report, indent=2))

            return report

        finally:
            git(clone, "bisect", "reset")


def main():

    if sys.argv[1:] == ["--probe"]:
        return probe()

    parser = argparse.ArgumentParser()

    parser.add_argument("repository", type=Path)
    parser.add_argument("good")
    parser.add_argument("bad")
    parser.add_argument("--output", required=True, type=Path)

    args = parser.parse_args()

    investigate(
        args.repository,
        args.good,
        args.bad,
        args.output
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
