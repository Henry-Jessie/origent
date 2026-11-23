from __future__ import annotations

from textwrap import dedent

from harness.repos.common import (
    FileSpec,
    ImageBase,
    ImageDefault,
    PreparedTaskSpec,
    Profile,
    RepoTemplate,
    checkout_source_stage,
    lowercase_repo_workdir,
    prepared_snapshot_stage,
)


REPO = "RT-Thread/rt-thread"
WORKDIR = lowercase_repo_workdir(REPO)
BASE_COMMIT_PATH = "/opt/repoenv/base_commit.txt"
EXTRA_BASE_COMMITS = ("6c8886262ffa43df33d71d8f833af4c7dc9ea00c",)
PROFILES = {
    "legacy-py2-scons3-gcc11": Profile(
        name="legacy-py2-scons3-gcc11",
        image_name="hwe-rt-thread-legacy-py2-gcc11:v2",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
    "modern-py3-scons4-gcc11": Profile(
        name="modern-py3-scons4-gcc11",
        image_name="hwe-rt-thread-modern-py3-gcc11:v3",
        base_image="ubuntu:22.04",
        workdir=WORKDIR,
    ),
}


def _base_packages(profile_name: str) -> str:
    compiler = "gcc-11 g++-11"
    multilib = "gcc-11-multilib g++-11-multilib libc6-dev-i386"
    python = (
        "libbz2-dev libgdbm-dev liblzma-dev libsqlite3-dev tk-dev"
        if profile_name.startswith("legacy-")
        else "python3 python3-dev python3-pip"
    )
    return (
        "git ca-certificates bash curl wget jq patch diffutils xz-utils unzip zip "
        "tar gzip bzip2 file findutils make cmake ninja-build ccache pkg-config "
        "gawk bison flex gettext libncurses-dev libreadline-dev libpcap-dev "
        "libsdl2-dev libssl-dev libffi-dev zlib1g-dev uuid-dev "
        "gcc-arm-none-eabi qemu-system-arm qemu-system-x86 qemu-system-misc "
        "expect socat procps less "
        f"{compiler} {multilib} {python}"
    )


def _runtime_env(profile_name: str) -> str:
    return dedent(
        f"""
        ENV GIT_LFS_SKIP_SMUDGE=1 \
            GIT_TERMINAL_PROMPT=0 \
            LC_ALL=C.UTF-8 \
            LANG=C.UTF-8 \
            CC=gcc-11 \
            CXX=g++-11 \
            RTT_CC=gcc \
            RTT_EXEC_PATH=/usr/local/bin
        """
    ).strip()


def _scons_install(profile_name: str) -> str:
    if profile_name.startswith("legacy-"):
        return dedent(
            """
            RUN curl -fsSL --retry 5 \
                  https://www.python.org/ftp/python/2.7.18/Python-2.7.18.tgz \
                  -o /tmp/Python-2.7.18.tgz && \
                echo "da3080e3b488f648a3d7a4560ddee895284c3380b11d6de75edb986526b9a814  /tmp/Python-2.7.18.tgz" | \
                  sha256sum -c - && \
                tar -xzf /tmp/Python-2.7.18.tgz -C /tmp && \
                cd /tmp/Python-2.7.18 && \
                ./configure --prefix=/opt/python2 --enable-unicode=ucs4 && \
                make -j8 && \
                make install && \
                ln -s /opt/python2/bin/python2.7 /usr/local/bin/python2 && \
                rm -rf /tmp/Python-2.7.18 /tmp/Python-2.7.18.tgz

            RUN curl -fsSL --retry 5 \
                  https://bootstrap.pypa.io/pip/2.7/get-pip.py \
                  -o /tmp/get-pip.py && \
                python2 /tmp/get-pip.py 'pip<21' 'setuptools<45' wheel && \
                python2 -m pip install --no-cache-dir SCons==3.0.1 && \
                ln -s /opt/python2/bin/python2.7 /usr/local/bin/python && \
                ln -s /opt/python2/bin/scons /usr/local/bin/scons && \
                rm -f /tmp/get-pip.py
            """
        ).strip()
    return dedent(
        """
        RUN python3 -m pip install --no-cache-dir \
              SCons==4.8.1 kconfiglib==14.1.0
        """
    ).strip()


def _toolchain_setup(profile_name: str) -> str:
    python = "python2" if profile_name.startswith("legacy-") else "python3"
    return dedent(
        f"""
        RUN ln -sf /usr/bin/gcc-11 /usr/local/bin/gcc && \
            ln -sf /usr/bin/g++-11 /usr/local/bin/g++ && \
            ln -sf /usr/bin/gcc-11 /usr/local/bin/cc && \
            ln -sf /usr/bin/gcc-11 /usr/bin/gcc && \
            ln -sf /usr/bin/g++-11 /usr/bin/g++ && \
            ln -sf /usr/bin/gcc-11 /usr/bin/cc && \
            git --version && gcc --version && g++ --version && \
            {python} --version && scons --version && \
            arm-none-eabi-gcc --version && qemu-system-arm --version
        """
    ).strip()


def _clone_repository() -> str:
    refs = " ".join(EXTRA_BASE_COMMITS)
    return dedent(
        f"""
        RUN mkdir -p /workspace && \
            git clone https://github.com/{REPO}.git {WORKDIR} && \
            cd {WORKDIR} && \
            for sha in {refs}; do \
              git fetch --no-tags origin "$sha"; \
              git update-ref "refs/hwe-selected/$sha" "$sha"; \
            done
        """
    ).strip()


def _rebuild_helper() -> str:
    return dedent(
        """
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/rt-thread/bsp/simulator
        export RTT_CC=gcc
        export RTT_EXEC_PATH=/usr/local/bin
        scons -j8

        for image in rtthread rtthread.elf rtthread.axf; do
          if [[ -x "$image" ]]; then
            echo "[RT-Thread] simulator image: $PWD/$image"
            file "$image"
            exit 0
          fi
        done
        echo "[RT-Thread] simulator build produced no executable" >&2
        exit 20
        """
    ).strip()


def _host_compat_helper() -> str:
    return dedent(
        r"""
        #!/usr/bin/env python3
        from pathlib import Path

        simulator = Path("bsp/simulator")
        for path in (simulator / "SConstruct", simulator / "rtconfig.py"):
            if not path.exists():
                continue
            text = path.read_text(encoding="latin-1")
            text = text.replace("-lwinmm", "")
            text = text.replace("'winmm',", "").replace('"winmm",', "")
            text = text.replace("'winmm'", "").replace('"winmm"', "")
            path.write_text(text)

        compiler_headers = Path("components/libc/compilers")
        host_headers = {
            "sys/types.h": ("TYPES", "sys/types.h"),
            "sys/stat.h": ("STAT", "sys/stat.h"),
            "sys/time.h": ("TIME", "sys/time.h"),
            "unistd.h": ("UNISTD", "unistd.h"),
            "termios.h": ("TERMIOS", "termios.h"),
        }
        for pattern, (guard, include) in host_headers.items():
            content = (
                f"#ifndef HWE_RTT_HOST_{guard}_H\n"
                f"#define HWE_RTT_HOST_{guard}_H\n"
                f"#include_next <{include}>\n"
                "#endif\n"
            )
            for path in compiler_headers.rglob(pattern):
            path.write_text(content)
        host_time = (
            "#ifndef HWE_RTT_HOST_TIME_H\n"
            "#define HWE_RTT_HOST_TIME_H\n"
            "#include_next <time.h>\n"
            "#endif\n"
        )
        for path in compiler_headers.rglob("time.h"):
            if path.parent.name != "sys":
            path.write_text(host_time)

        newlib_sconscript = compiler_headers / "newlib" / "SConscript"
        if newlib_sconscript.exists():
            text = newlib_sconscript.read_text(encoding="latin-1").replace(
                "    else:\n        src += ['minilib.c']",
                "    elif not GetDepend('RT_USING_NOLIBC'):\n"
                "        src += ['minilib.c']",
            )
            newlib_sconscript.write_text(text)

        ctime = compiler_headers / "common" / "ctime.c"
        if ctime.exists():
            text = ctime.read_text(encoding="latin-1").replace(
                "int gettimeofday(struct timeval *tv, struct timezone *tz)\n{",
                "int gettimeofday(struct timeval *tv, void *tz_arg)\n"
                "{\n"
                "    struct timezone *tz = (struct timezone *)tz_arg;",
            )
            if "DST_NONE" in text:
                text = "#ifndef DST_NONE\n#define DST_NONE 0\n#endif\n" + text
            ctime.write_text(text)

        for path in Path("components").rglob("*.c"):
            text = path.read_text(encoding="latin-1")
            if "struct tm" in text and "#include <time.h>" not in text:
                path.write_text("#include <time.h>\n" + text)
        """
    ).strip()


def _prepare_helper(profile_name: str) -> str:
    common_setup = dedent(
        """
        if ! grep -q '^#define RT_USING_NOLIBC' bsp/simulator/rtconfig.h; then
          printf '\n#ifndef RT_USING_NOLIBC\n#define RT_USING_NOLIBC\n#endif\n' \
            >> bsp/simulator/rtconfig.h
        fi
        if ! grep -q '^#define RT_CPUS_NR' bsp/simulator/rtconfig.h; then
          printf '\n#ifndef RT_CPUS_NR\n#define RT_CPUS_NR 1\n#endif\n' \
            >> bsp/simulator/rtconfig.h
        fi
        sed -i \
          -e '/^#define RT_USING_LIBC$/d' \
          -e '/^#define RT_USING_NEWLIB$/d' \
          -e '/^#define RT_USING_NEWLIBC$/d' \
          -e '/^#define RT_LIBC_USING_TIME$/d' \
          bsp/simulator/rtconfig.h
        if [[ -f bsp/simulator/.config ]]; then
          sed -i 's/^CONFIG_RT_LIBC_USING_TIME=y$/# CONFIG_RT_LIBC_USING_TIME is not set/' \
            bsp/simulator/.config
        fi
        if grep -q "ObjRemove(objs,.*components.c" bsp/simulator/SConstruct; then
          sed -i '/^#define RT_USING_COMPONENTS_INIT$/d' bsp/simulator/rtconfig.h
          if [[ -f bsp/simulator/.config ]]; then
            sed -i 's/^CONFIG_RT_USING_COMPONENTS_INIT=y$/# CONFIG_RT_USING_COMPONENTS_INIT is not set/' \
              bsp/simulator/.config
          fi
        fi
        if ! grep -q '^#define RT_BACKTRACE_LEVEL_MAX_NR' bsp/simulator/rtconfig.h; then
          printf '\n#ifndef RT_BACKTRACE_LEVEL_MAX_NR\n#define RT_BACKTRACE_LEVEL_MAX_NR 32\n#endif\n' \
            >> bsp/simulator/rtconfig.h
        fi
        sed -i '/^#define RT_USING_DFS_WINSHAREDIR/d' \
          bsp/simulator/rtconfig.h
        if [[ -f include/rtlibc.h ]]; then
          printf '%s\n' \
            '#ifndef RTLIBC_H__' \
            '#define RTLIBC_H__' \
            '#include <stddef.h>' \
            '#include <errno.h>' \
            '#include <sys/types.h>' \
            '#include <sys/stat.h>' \
            '#include <signal.h>' \
            '#include <termios.h>' \
            '#include <time.h>' \
            '#ifndef O_RDONLY' \
            '#define O_RDONLY 00000000' \
            '#define O_WRONLY 00000001' \
            '#define O_RDWR 00000002' \
            '#define O_ACCMODE 00000003' \
            '#define O_CREAT 00000100' \
            '#define O_EXCL 00000200' \
            '#define O_TRUNC 00001000' \
            '#define O_APPEND 00002000' \
            '#define O_NONBLOCK 00004000' \
            '#define O_DIRECTORY 00200000' \
            '#define F_GETFL 3' \
            '#define F_SETFL 4' \
            '#endif' \
            '#ifndef DT_UNKNOWN' \
            '#define DT_UNKNOWN 0' \
            '#define DT_DIR 4' \
            '#define DT_REG 8' \
            '#endif' \
            '#endif' > include/rtlibc.h
        fi
        /usr/local/bin/hwe-rtthread-host-compat
        """
    ).strip()
    legacy_setup = dedent(
        """
        ln -sfn x86_64-linux-gnu/asm /usr/include/asm
        if grep -q 'elf32-i386' bsp/simulator/gcc.ld && \
           ! grep -q "DEVICE = ' -m32 '" bsp/simulator/rtconfig.py; then
          sed -i "0,/DEVICE = '  '/s//DEVICE = ' -m32 '/" \
            bsp/simulator/rtconfig.py
        fi
        """
    ).strip()
    return dedent(
        f"""
        #!/usr/bin/env bash
        set -euo pipefail

        cd /workspace/rt-thread
        test -f bsp/simulator/SConstruct
        {common_setup}
        {legacy_setup}
        rm -f bsp/simulator/.sconsign.dblite
        /usr/local/bin/hwe-rtthread-rebuild
        """
    ).strip()


def _profile_prepare(base_commit: str) -> str:
    return dedent(
        f"""
        echo "[RT-Thread] prepare simulator at {base_commit}"
        /usr/local/bin/hwe-rtthread-prepare
        """
    ).strip()


class RTThreadImageBase(ImageBase):
    def dockerfile(self) -> str:
        profile_name = self.profile.name
        return "\n\n".join(
            [
                f"FROM {self.base_image}",
                "ENV DEBIAN_FRONTEND=noninteractive",
                _runtime_env(profile_name),
                (
                    "RUN apt-get -o Acquire::Check-Date=false update && \\\n"
                    f"    apt-get install -y --no-install-recommends {_base_packages(profile_name)} && \\\n"
                    "    rm -rf /var/lib/apt/lists/*"
                ),
                _scons_install(profile_name),
                _toolchain_setup(profile_name),
                _clone_repository(),
                "COPY hwe-rtthread-prepare /usr/local/bin/hwe-rtthread-prepare",
                "COPY hwe-rtthread-rebuild /usr/local/bin/hwe-rtthread-rebuild",
                "COPY hwe-rtthread-host-compat /usr/local/bin/hwe-rtthread-host-compat",
                (
                    "RUN chmod 0755 /usr/local/bin/hwe-rtthread-prepare \\\n"
                    "    /usr/local/bin/hwe-rtthread-rebuild \\\n"
                    "    /usr/local/bin/hwe-rtthread-host-compat"
                ),
                f"WORKDIR {self.workdir}",
                'CMD ["/bin/bash"]',
            ]
        )

    def files(self) -> list[FileSpec]:
        return [
            FileSpec("hwe-rtthread-prepare", _prepare_helper(self.profile.name) + "\n"),
            FileSpec("hwe-rtthread-rebuild", _rebuild_helper() + "\n"),
            FileSpec("hwe-rtthread-host-compat", _host_compat_helper() + "\n"),
        ]


class RTThreadImageDefault(ImageDefault):
    def dockerfile(self) -> str:
        return dedent(
            f"""
            FROM {self.image_name}

            COPY prepare.sh /home/prepare.sh
            RUN --mount=type=cache,id=hwe-rtthread-scons,target=/root/.cache/scons \
                bash /home/prepare.sh && rm -f /home/prepare.sh

            WORKDIR {self.workdir}
            CMD ["/bin/bash"]
            """
        ).strip()

    def files(self) -> list[FileSpec]:
        setup = self.task.prepare_script.strip() or _profile_prepare(self.task.base_commit)
        body = "\n\n".join(
            [
                "#!/usr/bin/env bash\nset -euo pipefail\n\n"
                + checkout_source_stage(
                    workdir=self.workdir,
                    base_commit=self.task.base_commit,
                ),
                setup.rstrip(),
                prepared_snapshot_stage(
                    workdir=self.workdir,
                    base_commit_path=BASE_COMMIT_PATH,
                ),
            ]
        )
        return [FileSpec("prepare.sh", body + "\n")]


class RTThreadTemplate(RepoTemplate):
    repo = REPO
    language = "c"

    def profiles(self) -> dict[str, Profile]:
        return PROFILES

    def image_base(self, profile_name: str) -> ImageBase:
        return RTThreadImageBase(self.get_profile(profile_name))

    def image_default(
        self,
        profile_name: str,
        task: PreparedTaskSpec,
    ) -> ImageDefault:
        return RTThreadImageDefault(self.get_profile(profile_name), task)


template = RTThreadTemplate()
