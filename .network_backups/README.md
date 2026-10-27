# Network configuration backups

`20261027T085419Z/` contains the LAN scripts and configuration saved before adding the Tailscale launchers. `llm/` paths are relative to the turtlebot-llm repository; `backend/` paths are relative to the Backend repository. The saved LAN IP is historical and must be replaced with the current VM LAN IP before use.

These files are reference snapshots. They are not sourced by the launchers. To return to LAN, stop the Tailscale nodes when no Goal is pending and use the existing LAN launchers in fresh terminals; restoring source files is not required.

The separate `.llm_vm_fix_backups/` directory contains the pre-patch source snapshots and installer journals for the VM v2 and clock-skew patches. Keep those files unchanged when using the original installer's rollback checks.
