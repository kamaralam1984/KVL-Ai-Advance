# Ransomware / infrastructure compromise

- **Contain:** isolate the host from the network and do not pay. Revoke every credential: provider keys, `.env` secrets, deploy tokens, SSH keys.
- **Preserve evidence:** disk images and logs, before you rebuild.
- **Recover:** rebuild on clean infrastructure from source plus verified off-host backups, with new keys everywhere.
- **Validate:** full CI suite, restore-test checks, secret scan.
- **Communicate:** customers and authorities as legally required.
- **Review:** an external forensic review is recommended.
