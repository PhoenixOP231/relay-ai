# Roadmap

## Before a wider Windows release

- Repeat disconnected Windows 10 and 11 installs with the 1.2.0 installer on clean machines. Verify first chat, upgrade, uninstall and data retention.
- Sign the installer and desktop launcher with a publisher certificate.
- Test large GGUF imports across different RAM and storage limits.

## Next experiments

- Compare cold and warm first-token latency across CPU models and context lengths. Report distributions by hardware.
- Exercise a read-only external MCP server with disposable data, including approval denial and disconnects.
- Validate backup restoration and concurrent usage on a separate PostgreSQL deployment.

See [test results](docs/benchmarks.md) for current coverage.
