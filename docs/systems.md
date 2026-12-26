# Running on different machines

In the [Mac workflow](benchmark-workflow.md), the controller records its platform, the Lima guest records client inventory and an operator snapshot identifies the engine host. Use a fresh series when changing topology.

A new run records inventory v1 automatically before measurement. The JSON `machine` object and the Markdown machine table distinguish the client running spark-eval from the server performing inference. Inspect the fields offline with `uv run spark-eval machine`.

## Record the server environment

On the machine running the engine, capture a snapshot from the same environment or container. Pass the engine's virtual environment if available. On a remote system, copy the reviewed snapshot to the evaluator before the run. With a native engine, omit `--python-env`. A new snapshot needs a fresh filename.

```bash
uv run spark-eval machine --python-env ../vllm/.venv-q4 --save .local/server-01.json
uv run spark-eval run speed -p vllm-qwen4-dec --server-spec .local/server-01.json --smoke
```

All runs and sweep points collect the evaluator host, even without `--telemetry`. The client cannot discover server hardware through a generic OpenAI endpoint. Without a snapshot, remote details remain unknown. A loopback URL could be an SSH tunnel. The evaluator marks it unverified. When both processes share the machine, a server snapshot can still document a different Python environment. Include the same options on a diagnostic recheck.

`--server-spec` attaches a timestamped, allowlisted snapshot and its digest as an operator declaration. Review it for freshness, the actual GPU assignment and container visibility. The digest identifies the data and cannot authenticate the server. Keep endpoint discovery, the optional [runtime evidence](operations.md) and the [whole-run telemetry](telemetry.md) separate. The host and systemd service monitor always observe the evaluator machine. Application metrics come from the selected endpoint.

## What the fields mean

| Group | Recorded when observable |
|---|---|
| System | Vendor, product, family, architecture, OS ID, name, release, build and kernel |
| CPU | Model names with logical thread counts, physical cores from Linux sibling groups, logical CPUs and processors available to Python |
| Memory | OS-visible total RAM and configured swap in MiB. Unified-memory systems may have no dedicated VRAM reading. |
| GPU | All NVIDIA devices visible to nvidia-smi, model, compute capability, driver, dedicated total and free MiB, power cap and draw in W, temperature in °C, utilization percentage and SM clock in MHz. Linux DRM vendor and device IDs are recorded separately. |
| Firmware | BIOS vendor, version, release and date, embedded controller, UEFI devices, CPU microcode, GPU VBIOS and GSP, NIC firmware and option ROM, RDMA and storage controller revisions |
| CUDA | Driver API version from nvidia-smi, compiler toolkit from nvcc on PATH, runtime package from the supplied environment. These can differ. |
| Software | Evaluator Python and package version, Git revision, Pi version for Pi runs, engine version when exported, optional virtual environment Python and selected packages including Torch, Triton, FlashInfer, NCCL, Transformers, SGLang and vLLM |

The environment reader inspects package metadata without launching its interpreter. Unavailable properties stay null or absent. A missing driver field cannot establish that the system has no GPUs. Detailed GPU probes currently focus on NVIDIA. The inventory is best effort outside Linux. The full agent sandbox still requires Linux user and mount namespaces, Bubblewrap and systemd.

`compare` prints changes in stable machine and software fields. Timestamps, instantaneous load, clock, free-memory and power readings stay in individual reports. A different machine or software stack makes the result a comparison of complete setups. Keep separate data roots for independent baseline selections. Earlier records keep their original evidence.

## Firmware evidence

Firmware fields use the `firmware_` prefix for the evaluator and `server_firmware_` for an attached server snapshot. They appear in the machine table and in stable-field comparisons. Capture a fresh server snapshot after updating firmware or rebooting into a different version. Historical snapshots remain valid without these optional fields.

| Source | Scope |
|---|---|
| Linux DMI and sysfs | BIOS, embedded controller release, CPU 0 microcode, NVMe, SCSI host adapters and RDMA |
| Linux network driver query | Per-interface driver, firmware revision and option ROM where supplied. Uses the read-only ethtool ioctl directly. |
| NVIDIA SMI | VBIOS and GSP firmware per GPU when the XML device count agrees with the GPU inventory |
| Optional local fwupd inventory | Recognized UEFI capsules, embedded controllers, Thunderbolt, supported docks, TPM and management controllers when exposed |

These probes need no privilege escalation and never install or update firmware. The evaluator reads installed versions only. It discards interface names, firmware device IDs, MAC addresses, board identifiers appended by drivers and raw probe output. Driver version strings may include extra build information. The collector keeps the leading firmware revision. Some systems expose only a generic UEFI device label.

NIC rows are sorted by driver and version. Controller revisions are sorted within each category. Indices distinguish entries within a snapshot and cannot track an individual physical device across changes. Multiple interfaces can share a controller. A NIC can also appear in the RDMA group. Compare version sets and multiplicities before attributing a change. Missing access, missing tools and unsupported version formats can all leave fields unknown. A newly visible version alone does not establish a firmware update.

## Sharing

Inventory excludes hostnames, raw command output, environment paths, network addresses, serial-number fields, GPU UUIDs and persistent machine IDs. Review hardware names and build labels before publishing. Combinations of uncommon system characteristics can be identifying. Keep `.local/` private. The `--smoke` flag marks validation records and prevents baseline promotion. It does not move files or publish anything. Use a private `--root` for smoke history with links to the repository's `profiles` and `fixtures`. Public export should explicitly exclude validation records.
