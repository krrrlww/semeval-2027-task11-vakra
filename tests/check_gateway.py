"""CI integration test using a disposable, non-provider credential."""

import json
import os
import subprocess
import uuid
from pathlib import Path

from scripts.experiment import gateway_secret, image_tag


def main():
    project = "gateway-test-" + uuid.uuid4().hex[:12]
    with gateway_secret("test-only") as path:
        env = dict(
            os.environ,
            VAKRA_TAG=image_tag(),
            VAKRA_KEY_FILE=path,
            VAKRA_MODEL="test-model",
            VAKRA_BASE_URL="https://example.invalid/v1",
        )
        cmd = [
            "docker",
            "compose",
            "--env-file",
            "/dev/null",
            "-p",
            project,
            "-f",
            "compose.yaml",
            "-f",
            "infra/live.yaml",
        ]

        def compose(*args, **kwargs):
            return subprocess.run(cmd + list(args), env=env, check=True, **kwargs)

        cfg = json.loads(
            compose("config", "--format", "json", capture_output=True).stdout
        )
        assert cfg["networks"]["experiment"]["internal"]
        for name in ("agent", "tools"):
            svc = cfg["services"][name]
            assert set(svc["networks"]) == {"experiment"}
            assert not svc.get("secrets")
            assert svc["read_only"]
        assert not cfg["services"]["agent"].get("volumes")
        assert set(cfg["services"]["gateway"]["networks"]) == {"experiment", "egress"}
        try:
            compose(
                "up", "--wait", "--wait-timeout", "30", "--no-build", "-d", "gateway"
            )
            compose(
                "exec",
                "-T",
                "gateway",
                "python",
                "-c",
                "from pathlib import Path; assert Path('/run/secrets/provider_key').read_text() == 'test-only'",
            )
        finally:
            compose("down", "--timeout", "5")
    assert not Path(path).exists()


if __name__ == "__main__":
    main()
