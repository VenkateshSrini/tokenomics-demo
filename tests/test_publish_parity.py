"""publish.sh and publish.ps1 must print the same steps and the same command lines in --dry-run."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
BASH, PWSH = shutil.which("bash"), shutil.which("pwsh")
pytestmark = pytest.mark.skipif(not (BASH and PWSH), reason="needs bash and pwsh")

CASES = [
    (
        ["--dry-run", "--name", "demo_agent", "--region", "us-east-1", "--tag", "t1"],
        ["-DryRun", "-Name", "demo_agent", "-Region", "us-east-1", "-Tag", "t1"],
    ),
    (
        [
            "--dry-run",
            "--name",
            "demo_agent",
            "--region",
            "eu-west-1",
            "--tag",
            "t2",
            "--preset",
            "baseline",
            "--role-arn",
            "arn:aws:iam::123456789012:role/x",
        ],
        [
            "-DryRun",
            "-Name",
            "demo_agent",
            "-Region",
            "eu-west-1",
            "-Tag",
            "t2",
            "-Preset",
            "baseline",
            "-RoleArn",
            "arn:aws:iam::123456789012:role/x",
        ],
    ),
    (
        ["--dry-run", "--local-only", "--name", "demo_agent", "--tag", "t3"],
        ["-DryRun", "-LocalOnly", "-Name", "demo_agent", "-Tag", "t3"],
    ),
]


def run(cmd):
    out = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    return out.returncode, "\n".join(line.rstrip() for line in out.stdout.replace("\r", "").splitlines()), out.stderr


@pytest.mark.parametrize(("sh_args", "ps_args"), CASES)
def test_same_output(sh_args, ps_args):
    sh_code, sh_out, _ = run([BASH, "deploy/publish.sh", *sh_args])
    ps_code, ps_out, _ = run([PWSH, "-NoProfile", "-File", "deploy/publish.ps1", *ps_args])
    assert sh_code == ps_code == 0
    assert sh_out == ps_out
    assert "[7/7] Done" in sh_out and sh_out.count("\n+ ") >= 3


def test_invalid_name_rejected_before_any_aws_call():
    for cmd in (
        [BASH, "deploy/publish.sh", "--name", "9bad-name"],
        [PWSH, "-NoProfile", "-File", "deploy/publish.ps1", "-Name", "9bad-name"],
    ):
        code, out, err = run(cmd)
        assert code != 0 and "Invalid --name" in err and "aws" not in out.replace("aws-", "")


def test_anthropic_refused_by_default():
    code, _, err = run([BASH, "deploy/publish.sh", "--dry-run", "--name", "ok", "--provider", "anthropic"])
    assert code != 0 and "Refusing to deploy" in err
