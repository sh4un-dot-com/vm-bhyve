---
name: Beta feedback
about: Report a reproducible issue or share a hardware compatibility result
title: "[Beta] "
labels: ""
assignees: ""
---

## Summary

Describe the behavior, compatibility result or improvement you are reporting.

## Environment

- vm-bhyve version (`vm version`)
- FreeBSD release and architecture (`freebsd-version -ku`, `uname -m`)
- Guest operating system and template
- Datastore and network backend, where relevant
- GPU, PCI group and driver versions for passthrough or streaming reports

## Steps and observations

Describe the steps you took, the expected outcome, and the actual result. For a successful hardware report, include the tested boot, reboot and shutdown or handoff sequence.

## Diagnostics

Include relevant excerpts from `vm doctor`, `vm list -J -a`, `vm profile plan`, the guest log or Plasma command output. Remove private keys, credentials and any sensitive local information from public reports.

For performance reports, include the workload, settings and repeatable before-and-after measurements.
