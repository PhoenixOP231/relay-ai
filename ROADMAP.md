# Roadmap

## Before a wider Windows release

- Repeat disconnected Windows 10 and 11 installs with the CPU preview on clean machines. Verify first chat, upgrade, uninstall and data retention.
- Sign the installer and desktop launcher with a publisher certificate.
- Test the upgrade path between the CPU and GPU builds, including cleanup of old runtime files.

## Next experiments

- Compare cold and warm first-token latency across CPU models and context lengths. Report distributions by hardware.
- Exercise a read-only external MCP server with disposable data, including approval denial and disconnects.
- Validate backup restoration and concurrent usage on a separate PostgreSQL deployment.

See [test results](docs/benchmarks.md) for current coverage.
