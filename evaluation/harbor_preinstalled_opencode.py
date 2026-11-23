import shlex
from typing import override

from harbor.agents.installed.opencode import OpenCode
from harbor.environments.base import BaseEnvironment


class PreinstalledOpenCode(OpenCode):
    """Use the pinned read-only OpenCode runtime mounted by the job config."""

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        if self._version is None:
            raise ValueError("PreinstalledOpenCode requires an explicit version")
        expected_version = shlex.quote(self._version)
        await self.exec_as_root(
            environment,
            command=(
                "set -euo pipefail; "
                "test -x /opt/opencode-ai/bin/.opencode; "
                "test \"$(/opt/opencode-ai/bin/.opencode --version)\" = "
                f"{expected_version}; "
                "mkdir -p /root/.nvm; "
                ": > /root/.nvm/nvm.sh; "
                "ln -sf /opt/opencode-ai/bin/.opencode /usr/local/bin/opencode; "
                "opencode --version"
            ),
        )
