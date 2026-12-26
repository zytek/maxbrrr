# Linux runner on Apple Silicon

Use a dedicated Lima VM named `spark-eval`. The [recipe](../ops/lima/runner.yaml)
selects a dated ARM64 Debian 13 cloud image by SHA-512, VZ, 8 vCPUs, 16 GiB RAM
and a 64 GiB virtual disk. Plain mode disables shared host mounts, automatic
forwards, SSH agent forwarding and containerd. Keep target keys and model files
off the guest.

## First boot

From the checkout on the Mac, with Lima 2.3.1 or later installed, run

```sh
limactl template validate ops/lima/runner.yaml
limactl list
limactl create -y --name spark-eval ops/lima/runner.yaml
limactl start -y spark-eval
```

If that name already exists, inspect its original configuration before use.
Never provision another workload's VM. Retain the image cache for rebuilds.
A missing image, package or release archive requires a reviewed replacement
and another qualification.

Run this once as the Lima login. It uses sudo **inside the guest**. The script
expects the dedicated hostname, checks the kernel and package pins, installs
verified release archives, disables Debian's scheduled updates and enables a
persistent user manager for the separate unprivileged `benchmark` login.
Re-running the same recipe checks the installation. A changed recipe fails.

```sh
cfg="$HOME/.lima/spark-eval/ssh.config"
COPYFILE_DISABLE=1 tar --no-xattrs -C ops/lima -cf - runner.yaml provision.sh toolchain.lock |
  ssh -F "$cfg" -o ControlPath=none -o ForwardAgent=no lima-spark-eval '
    set -e
    d=$(mktemp -d)
    tar -xf - -C "$d"
    cd "$d"
    sudo bash provision.sh
    cd
    rm -rf "$d"
  '
```

Always disable connection sharing with the administrative login when using
`-l benchmark`. Seed the guest's uv cache from the committed evaluator and
run a first offline check. The temporary directory remains in the guest so
you can inspect its report.

```sh
git archive HEAD -- src fixtures tests profiles research ops/lima uv.lock pyproject.toml |
  ssh -F "$cfg" -o ControlPath=none -o ForwardAgent=no -l benchmark lima-spark-eval '
    set -e
    cd "$(mktemp -d "$HOME/qualification.XXXXXXXX")"
    pwd
    tar -xf -
    uv sync --frozen --python /usr/bin/python3
    uv run --offline --frozen python ops/lima/doctor.py --width 1
  '
```

If the Mac can reach package mirrors but the guest cannot, add
`-o ExitOnForwardFailure=yes -R 127.0.0.1:1081` to the provisioning SSH
command and replace `sudo bash provision.sh` with
`sudo env HTTPS_PROXY=socks5h://127.0.0.1:1081 bash provision.sh`. For cache
seeding use the same SSH option and prefix only `uv sync` with
`HTTPS_PROXY=socks5h://127.0.0.1:1081`. End the temporary package proxy
connection before any measured job. This route is for **setup only**.

## Qualification and operation

After a reboot or checkout change run `uv run spark-eval runner doctor` from
the Mac. For a particular width use the staged checkout via the benchmark SSH
login and run `.venv/bin/python ops/lima/doctor.py --width 4`, choosing 1, 2
or 4. Keep the emitted JSON private. The staged directory's `doctor.json`
contains boot, source and recipe identifiers, package versions, free capacity,
pressure readings and the measured overlap. Save it before rerunning in place.

- The probes run through the production sandbox. They check the effective
  cgroup limits, nested namespaces, private network, tmpfs sizes and inodes,
  workspace export, Pi, Bash, Node with TypeScript, Python and Go. Each worker
  builds Go with a fresh sandbox cache. No model or inference server is needed.
- The full check includes offline tests for a real Pi tool exchange, good and
  bad repairs against a simulated endpoint, isolation, cancellation, unsafe
  exports and grading. Use `--quick` for repeated checks between jobs. It
  skips Go compilation and the integration tests. Run `uv run --offline
  --frozen pytest` for the whole suite, including slow Go fixture tests.
- A failure stops qualification. Check the user session and recipe first.
  Capacity needs two vCPUs and 2 GiB available per worker plus 1 GiB RAM
  headroom, with 1 GiB disk per worker plus 1 GiB spare. Inspect pressure
  separately. A successful overlap probe establishes local execution capacity
  only. Qualify target connectivity, launch identity and live throughput
  separately before promoting results.

Check state with `limactl list spark-eval`. After collecting jobs,
`limactl stop spark-eval` powers down the guest. Resume with
`limactl start -y spark-eval`. Rebuild deliberately for system and toolchain
updates. Preserve the previous [lock](../ops/lima/toolchain.lock), image and
evidence for comparison.
