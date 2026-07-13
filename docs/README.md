# LLMOps platform documentation

Start here:

- [Architecture](architecture.md) explains components, trust boundaries, and data flow.
- [Systems of record](system-of-record.md) assigns authority and recovery order.
- [Local OrbStack](local-orbstack.md) covers a safe macOS development environment.
- [Fine-tuning pipeline](training.md) defines the accelerator-image, dataset, and MLflow contract.
- [Operator guide](operator-guide.md) covers deployment, releases, health, and routine work.
- [Security and threat model](security-threat-model.md) records threats, controls, and residual risk.
- [Data privacy and retention](data-privacy-retention.md) defines handling and deletion guidance.
- [Architecture decisions](adr/README.md) records accepted technology choices.
- [Runbooks](runbooks/README.md) provide short incident and maintenance procedures.

Operational commands in these documents assume a namespace in `LLMOPS_NAMESPACE` and an
explicit kube context in `KUBE_CONTEXT`. Never rely on whichever production context happens to
be current.
