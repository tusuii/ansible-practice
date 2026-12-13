# Multi-OS Ansible Practice Lab with Containerlab

A production-style **Ansible** automation lab running on a **Debian Linux** control node managing a multi-OS fleet (**Ubuntu 24.04**, **Rocky Linux 9**, and **Alpine Linux 3.21**) orchestrated with **Containerlab** and **Docker**.

This repository mirrors real-world Ansible engineering practices: dedicated non-root SSH access with key-only authentication, least-privilege `sudo` escalation, hand-written static YAML inventory, variable precedence (`defaults` → `group_vars` → `host_vars`), Jinja2 templates, idempotent handlers, modular roles, tags, and AES-256 encrypted secrets via Ansible Vault.

---

## Table of Contents

1. [Lab Architecture & Design Decisions](#lab-architecture--design-decisions)
2. [Repository Directory Structure](#repository-directory-structure)
3. [Prerequisites](#prerequisites)
4. [Quickstart: Bootstrap From Scratch](#quickstart-bootstrap-from-scratch)
5. [What Was Built & Practiced (Step-by-Step)](#what-was-built--practiced-step-by-step)
6. [Command Reference & Explanations](#command-reference--explanations)
7. [Real-World Gotchas & Troubleshooting](#real-world-gotchas--troubleshooting)
8. [Git Hygiene & Security Policy](#git-hygiene--security-policy)
9. [Teardown & Cleanup](#teardown--cleanup)
10. [Planned Next Steps](#planned-next-steps)

---

## Lab Architecture & Design Decisions

### Node Topology (`172.30.30.0/24`)

| Node Name | Container Image | OS Family | Package Manager | Management IP | Ansible Group | Effective `server_role` |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `ubuntu1` | `clab-ansible-ubuntu:24.04` | Debian | `apt` | `172.30.30.11` | `web` | `web-server` (`group_vars/web.yml`) |
| `ubuntu2` | `clab-ansible-ubuntu:24.04` | Debian | `apt` | `172.30.30.12` | `web` | `web-canary` (`host_vars/ubuntu2.yml`) |
| `rocky1` | `clab-ansible-rocky:9` | RedHat | `dnf` | `172.30.30.21` | `db` | `database-primary` (`group_vars/db/vars.yml`) |
| `alpine1` | `clab-ansible-alpine:3.21` | Alpine | `apk` | `172.30.30.31` | `edge` | `edge-gateway` (`group_vars/edge.yml`) |

### Key Architecture Choices

* **Debian Host as Control Node:** Ansible runs directly on the host machine and connects to Containerlab containers over a dedicated Docker management bridge (`mgmt-ansible-lab`).
* **Custom Management Subnet (`172.30.30.0/24`):** Containerlab's default `172.20.20.0/24` subnet often collides with existing Docker Compose networks. Defining an explicit `mgmt:` block isolates this lab and allows pinned static IPs.
* **Key-Only SSH + Non-Root `ansible` User:** Rather than using the Ansible Docker connection plugin or direct `root` SSH, each image creates a dedicated `ansible` user with passwordless `sudo`, disables root login (`PermitRootLogin no`), and disables password auth (`PasswordAuthentication no`).
* **Hand-Written Static Inventory:** While Containerlab auto-generates an `ansible-inventory.yml`, this lab uses a hand-crafted `ansible/inventory.yml` to mirror production inventory design and multi-tier group layouts.
* **Lightweight `sshd` as PID 1:** Each container runs `/usr/sbin/sshd -D -e` directly in the foreground for sub-second boot times and zero cgroup v2 friction.
* **FreeBSD Deferred to Phase 2:** Containerlab runs FreeBSD (`kind: freebsd`) as a QEMU VM inside Docker (`vrnetlab`), which requires hardware virtualization (`/dev/kvm`). Because `/dev/kvm` was unavailable on the host, Phase 1 focuses on three native Linux OS families (`Debian`, `RedHat`, `Alpine`).

---

## Repository Directory Structure

```text
network-lab/
├── .gitignore                              # Blocks private SSH keys, vault passwords, & clab runtime state
├── README.md                               # Project documentation & command guide
├── ansible-lab.clab.yml                    # Containerlab topology with static mgmt-ipv4 assignments
└── ansible/
    ├── ansible.cfg                         # Local Ansible behavior (SSH pipelining, YAML output, nocows)
    ├── inventory.yml                       # Production-style static YAML inventory (web, db, edge)
    ├── site.yml                            # Master entry-point playbook (roles, secrets, tags)
    ├── images/
    │   ├── Dockerfile.ubuntu               # Ubuntu 24.04 + sshd + python3 + sudo + ansible user
    │   ├── Dockerfile.alpine               # Alpine 3.21  + sshd + python3 + sudo + ansible user
    │   └── Dockerfile.rocky                # Rocky 9      + sshd + python3 + sudo + ansible user
    ├── keys/
    │   └── .gitkeep                        # Keeps empty folder tracked; actual SSH keys are gitignored
    ├── group_vars/
    │   ├── all.yml                         # Shared baseline vars (lab_env, common_packages, fallback role)
    │   ├── web.yml                         # Web tier overrides (server_role, motd_border_char)
    │   ├── edge.yml                        # Edge tier overrides (server_role)
    │   └── db/
    │       ├── vars.yml                    # Readable DB vars referencing vaulted secrets
    │       └── vault.yml                   # AES-256 encrypted secrets (safe to commit)
    ├── host_vars/
    │   └── ubuntu2.yml                     # Host-specific override (web-canary)
    ├── templates/
    │   └── motd.j2                         # Standalone Jinja2 template used in 02-fleet-config.yml
    ├── playbooks/
    │   ├── 01-baseline.yml                 # Step 5: Cross-OS package installs & /etc/lab-role
    │   └── 02-fleet-config.yml             # Step 6: Loops, Jinja2 MOTD template, & handlers
    └── roles/
        └── common/                         # Step 7: Refactored production role
            ├── defaults/main.yml           # Lowest-precedence safe defaults (motd_border_char, ops_base_dir)
            ├── handlers/main.yml           # Config reload handler writing to /opt/ops/logs/reload.log
            ├── tasks/main.yml              # OS cache updates, package installs, dirs, & MOTD rendering
            └── templates/motd.j2           # Role-scoped Jinja2 template
```

---

## Prerequisites

Verify your Debian Linux control node has the required tools installed:

```bash
containerlab version
docker --version
ansible --version
```

### Optional: Install Ansible & VS Code Extensions on Debian

```bash
# Install Ansible cleanly via pipx (avoids system Python conflicts)
sudo apt update && sudo apt install -y pipx python3-venv sshpass
pipx ensurepath
exec $SHELL -l
pipx install --include-deps ansible

# Install official Red Hat Ansible extension for VS Code YAML support
code --install-extension redhat.ansible

# Check KVM availability (only required for Phase 2 FreeBSD vrnetlab VMs)
ls -l /dev/kvm 2>/dev/null || echo "kvm: NOT AVAILABLE"
```

---

## Quickstart: Bootstrap From Scratch

Because private SSH keys and Containerlab runtime artifacts are excluded from Git, follow these four steps after cloning the repository on any Linux machine.

### 1. Clone the Repository & Generate a Dedicated Lab SSH Key

```bash
git clone [https://github.com/tusuii/ansible-practice.git](https://github.com/tusuii/ansible-practice.git)
cd ansible-practice

# Generate a passphrase-free ed25519 key dedicated to this local lab
ssh-keygen -t ed25519 -f ansible/keys/clab_id_ed25519 -N "" -C "ansible-clab"
```

*What the flags do:*
* `-t ed25519`: Uses modern, fast, compact elliptic-curve cryptography.
* `-f ansible/keys/clab_id_ed25519`: Writes the private and `.pub` key inside the gitignored `ansible/keys/` directory so `~/.ssh` remains untouched.
* `-N ""`: Sets an empty passphrase for non-interactive lab automation.
* `-C "ansible-clab"`: Adds an identifying comment inside the public key.

### 2. Build the Three Ansible-Ready Container Images

Standard base container images (`ubuntu`, `alpine`, `rockylinux`) omit `openssh-server`, `python3`, and `sudo`. Each Dockerfile installs those dependencies, generates SSH host keys (`ssh-keygen -A`), creates the `ansible` user, unlocks the account in `/etc/shadow` (`*`) for key-only login, grants passwordless `sudo` via `/etc/sudoers.d/ansible`, and copies `ansible/keys/clab_id_ed25519.pub` into `/home/ansible/.ssh/authorized_keys`.

Run from the repository root (`ansible` at the end sets the Docker build context so `COPY keys/clab_id_ed25519.pub` works):

```bash
docker build -f ansible/images/Dockerfile.ubuntu -t clab-ansible-ubuntu:24.04 ansible
docker build -f ansible/images/Dockerfile.alpine -t clab-ansible-alpine:3.21 ansible
docker build -f ansible/images/Dockerfile.rocky  -t clab-ansible-rocky:9      ansible

# Verify all three images exist locally
docker images "clab-ansible-*"
```

### 3. Deploy the Containerlab Topology

Deploy via the **Containerlab VS Code Extension** (Activity Bar → Containerlab → Local Labs → `ansible-lab.clab.yml` → **Deploy**) or via CLI:

```bash
sudo containerlab deploy -t ansible-lab.clab.yml

# Inspect running containers and verify static IPv4 assignments
sudo containerlab inspect -t ansible-lab.clab.yml
```

Verify key-based SSH and passwordless `sudo` across all 4 containers before running Ansible:

```bash
for ip in 172.30.30.11 172.30.30.12 172.30.30.21 172.30.30.31; do
  echo -n "$ip -> "
  ssh -i ansible/keys/clab_id_ed25519 \
      -o StrictHostKeyChecking=no \
      -o UserKnownHostsFile=/dev/null \
      -o LogLevel=ERROR \
      ansible@"$ip" \
      'echo "$(hostname) | user=$(whoami) | sudo=$(sudo whoami)"'
done
```

Expected output:

```text
172.30.30.11 -> ubuntu1 | user=ansible | sudo=root
172.30.30.12 -> ubuntu2 | user=ansible | sudo=root
172.30.30.21 -> rocky1 | user=ansible | sudo=root
172.30.30.31 -> alpine1 | user=ansible | sudo=root
```

### 4. Run the Master Playbook (`site.yml`)

Move into `ansible/` so Ansible automatically loads `ansible/ansible.cfg`:

```bash
cd ansible

# Confirm local ansible.cfg is active
ansible --version | head -n 2

# Preview changes without modifying any containers (enter Vault password when prompted)
ansible-playbook site.yml --check --diff --ask-vault-pass

# Apply full configuration across Ubuntu, Rocky, and Alpine
ansible-playbook site.yml --diff --ask-vault-pass
```

---

## What Was Built & Practiced (Step-by-Step)

### Stage 1: Ansible Configuration & First Contact (`ansible.cfg`, `inventory.yml`)

Key production settings configured in `ansible/ansible.cfg`:
* `inventory = ./inventory.yml`: Uses our local static inventory automatically.
* `remote_user = ansible` & `private_key_file = ./keys/clab_id_ed25519`: Default SSH credentials.
* `become = False` (under `[privilege_escalation]`): Enforces least privilege—tasks only elevate to `root` when a play explicitly sets `become: true` or the CLI passes `-b`.
* `pipelining = True`: Streams module code over a single SSH session instead of transferring temporary files per task, cutting SSH overhead roughly in half.
* `ssh_args = -o ControlMaster=auto -o ControlPersist=60s -o UserKnownHostsFile=/dev/null`: Reuses persistent SSH connections for 60 seconds and prevents rebuilt lab containers from polluting `~/.ssh/known_hosts`.
* `interpreter_python = auto_silent`: Silently detects Python 3.12 on Ubuntu/Alpine and Python 3.9 on Rocky Linux.
* `result_format = yaml` & `nocows = 1`: Outputs clean YAML diffs and disables Ansible's `cowsay` ASCII banners.

Verification commands:

```bash
# Visualize inventory group/host hierarchy
ansible-inventory --graph

# Test SSH + remote Python execution across all 4 nodes (not ICMP ping)
ansible all -m ansible.builtin.ping

# Gather live OS distribution facts across all 3 OS families
ansible all -m ansible.builtin.setup -a "filter=ansible_distribution*"

# Target multiple groups with privilege escalation (-b)
ansible web:edge -b -m ansible.builtin.command -a "whoami"
```

---

### Stage 2: Cross-Distro Baseline & Variable Precedence (`playbooks/01-baseline.yml`)

Built a single playbook managing all three Linux distributions using:
* **OS Conditionals (`when:`):** Refreshes APT cache on `Debian` hosts (`ansible.builtin.apt`) and APK cache on `Alpine` hosts (`community.general.apk`) using modern `ansible_facts['os_family']` syntax.
* **OS-Agnostic Package Module (`ansible.builtin.package`):** Installs `git`, `jq`, and `tree` from `group_vars/all.yml` by automatically delegating to `apt`, `dnf`, or `apk`.
* **Variable Precedence Chain:** Verified that `/etc/lab-role` resolves variables in strict order of specificity:
  `roles/common/defaults/main.yml` < `group_vars/all.yml` < `group_vars/<group>.yml` < `host_vars/<host>.yml`

```bash
# Run baseline playbook
ansible-playbook playbooks/01-baseline.yml

# Verify variable precedence across all hosts
ansible all -m ansible.builtin.command -a "cat /etc/lab-role"
```

---

### Stage 3: Loops, Jinja2 Templates, and Handlers (`playbooks/02-fleet-config.yml`)

* **Loops (`loop:`):** Created `/opt/ops`, `/opt/ops/config`, and `/opt/ops/logs` with distinct permissions in a single `ansible.builtin.file` task.
* **Jinja2 Template (`templates/motd.j2`):** Rendered a dynamic `/etc/motd` banner using:
  * Filters: `{{ lab_env | upper }}`
  * Conditionals: `{% if inventory_hostname == 'ubuntu2' %}` canary warning
  * Cross-host peer discovery: `{% for host in groups['all'] %}` reading `hostvars[host]`
* **Handlers (`notify:` + `handlers:`):** Triggered `Record config reload` (logging timestamps to `/opt/ops/logs/reload.log`) **only** when `/etc/motd` actually changed.

```bash
# Apply and inspect exact line-by-line file diffs
ansible-playbook playbooks/02-fleet-config.yml --diff

# Re-run to verify idempotency (changed=0, handler stays silent)
ansible-playbook playbooks/02-fleet-config.yml

# Inspect rendered MOTD and handler log
ansible ubuntu2 -m ansible.builtin.command -a "cat /etc/motd"
ansible all -m ansible.builtin.command -a "cat /opt/ops/logs/reload.log"
```

---

### Stage 4: Production Role Refactoring (`roles/common` & `site.yml`)

Refactored standalone playbooks into a reusable role scaffolded via `ansible-galaxy`:

```bash
ansible-galaxy role init roles/common
```

* Moved tasks, templates, and handlers into `roles/common/{tasks,templates,handlers}/main.yml`.
* Added `motd_border_char: "="` and `ops_base_dir: /opt/ops` in `roles/common/defaults/main.yml`.
* Overrode `motd_border_char: "#"` in `group_vars/web.yml` so only `ubuntu1` and `ubuntu2` render `#` borders while `rocky1` and `alpine1` inherit `=`.
* Added `changed_when: false` to Alpine's `apk` cache update task to ensure true zero-change idempotency (`changed=0` across all 4 nodes).

---

### Stage 5: Secrets Management with Ansible Vault & Tags (`site.yml`)

Implemented the production `group_vars/<group>/{vars.yml,vault.yml}` directory pattern:

```bash
# Convert flat db.yml into a group_vars/db/ directory
mkdir -p group_vars/db
mv group_vars/db.yml group_vars/db/vars.yml

# Encrypt vault.yml in-place with AES-256
ansible-vault encrypt group_vars/db/vault.yml
```

* `group_vars/db/vars.yml` stays human-readable and references `db_password: "{{ vault_db_password }}"`.
* `group_vars/db/vault.yml` stores the actual secret encrypted (`$ANSIBLE_VAULT;1.1;AES256`).
* `site.yml` writes `/opt/ops/config/db.env` on `rocky1` with strict `0600` permissions and `no_log: true` so secrets never leak to stdout or logs.
* Tags (`baseline`, `secrets`) allow targeted execution:

```bash
# Run ONLY the secrets play
ansible-playbook site.yml --tags secrets --ask-vault-pass

# Run ONLY baseline on web nodes (succeeds WITHOUT vault password because db is excluded)
ansible-playbook site.yml --tags baseline --limit web

# Verify locked-down permissions and decrypted content on rocky1
ansible db -m ansible.builtin.command -a "ls -l /opt/ops/config/db.env" --ask-vault-pass
ansible db -m ansible.builtin.command -a "cat /opt/ops/config/db.env" --ask-vault-pass
```

---

## Command Reference & Explanations

### Containerlab & Docker Commands

| Command | What It Does |
| :--- | :--- |
| `docker build -f <Dockerfile> -t <tag> ansible` | Builds a local container image using `ansible/` as the build context so `COPY keys/...` can embed the SSH public key. |
| `docker images "clab-ansible-*"` | Lists only the custom lab images built for this project. |
| `sudo containerlab deploy -t ansible-lab.clab.yml` | Creates the `mgmt-ansible-lab` Docker network (`172.30.30.0/24`) and starts all 4 containers with static IPs. |
| `sudo containerlab inspect -t ansible-lab.clab.yml` | Displays running lab container names, kinds, images, states, and management IPs. |
| `sudo containerlab destroy -t ansible-lab.clab.yml --cleanup` | Stops and removes all containers, the management bridge, and generated `clab-ansible-lab/` runtime artifacts. |

### Ansible CLI Flags & Modules

| Command / Flag | What It Does |
| :--- | :--- |
| `ansible --version` | Shows Ansible Core version and confirms which `ansible.cfg` file is loaded. |
| `ansible-inventory --graph` | Prints a visual tree of all groups and hosts parsed from `inventory.yml`. |
| `ansible all -m ansible.builtin.ping` | Verifies SSH connectivity and Python interpreter availability on every managed host. |
| `ansible all -m ansible.builtin.setup -a "filter=..."` | Collects and filters live system facts (OS, kernel, IPs, CPU, memory) from remote hosts. |
| `ansible-playbook site.yml --check` | **Dry-run mode:** simulates tasks and predicts changes without modifying targets (skips `shell`/`command` handlers). |
| `ansible-playbook site.yml --diff` | **Applies changes** and displays unified before/after diffs for file and template updates. |
| `ansible-playbook site.yml --check --diff` | Safest production preview: shows exact file diffs **without** applying any changes. |
| `--tags <tag>` | Runs only tasks/roles marked with the specified tag (e.g., `--tags secrets` or `--tags baseline`). |
| `--limit <host_or_group>` | Restricts execution to a subset of inventory (e.g., `--limit web` or `--limit ubuntu2`). |
| `-b` / `--become` | Escalates privileges on remote hosts (via `sudo` as configured in `ansible.cfg`). |

### Ansible Vault Commands

| Command | What It Does |
| :--- | :--- |
| `ansible-vault encrypt <file>` | Encrypts an existing plaintext YAML file in-place using AES-256. |
| `ansible-vault view <file>` | Decrypts and displays a vaulted file in the terminal without modifying it on disk. |
| `ansible-vault edit <file>` | Opens a vaulted file in `$EDITOR` and automatically re-encrypts it upon saving. |
| `ansible-vault rekey <file>` | Rotates the Vault password on an encrypted file. |
| `--ask-vault-pass` | Prompts interactively for the Vault password during playbook or ad-hoc execution. |

---

## Real-World Gotchas & Troubleshooting

1. **Docker Subnet Pool Overlap (`172.20.20.0/24`):**
   * *Symptom:* `Failed to apply lab: Pool overlaps with other one on this address space.`
   * *Cause:* Containerlab's default `clab` bridge (`172.20.20.0/24`) overlapped an existing Docker network (`172.20.0.0/16`).
   * *Fix:* Defined an explicit top-level `mgmt:` block in `ansible-lab.clab.yml` using `172.30.30.0/24`.
2. **Unexpected ASCII Cows (`cowsay`):**
   * *Symptom:* Every play and task banner printed inside an ASCII cow.
   * *Cause:* Ansible automatically invokes `cowsay` if the binary is installed on the control node.
   * *Fix:* Added `nocows = 1` under `[defaults]` in `ansible/ansible.cfg`.
3. **Ubuntu `--check` Mode Failed (`python3-apt must be installed`):**
   * *Symptom:* Dry-run failed on Ubuntu `apt` tasks before the first live run.
   * *Cause:* Minimal `ubuntu:24.04` images lack `python3-apt`, which Ansible's `apt` module requires for check mode (normal runs auto-install it).
   * *Fix:* Running the baseline playbook normally once installs `python3-apt`, after which `--check --diff` works cleanly.
4. **Alpine `apk` Cache Missing & False `changed=1`:**
   * *Symptom:* `WARNING: opening from cache ... No such file or directory` on first run, followed by `changed=1` on every subsequent run.
   * *Cause:* `Dockerfile.alpine` used `apk add --no-cache`, leaving no package index. Additionally, `community.general.apk` with `update_cache: true` always reports `changed`.
   * *Fix:* Added a dedicated `community.general.apk` task with `update_cache: true` and `changed_when: false`.
5. **Ad-Hoc Commands Failing on Vaulted Group (`no vault secrets found`):**
   * *Symptom:* `ansible db -m command -a "..."` failed even though the command didn't reference any secret variable.
   * *Cause:* Ansible automatically parses all files inside `group_vars/db/` whenever a host in `db` is targeted.
   * *Fix:* Pass `--ask-vault-pass` when targeting `db` (or configure a gitignored `vault_password_file` in `ansible.cfg`).
6. **`--diff` vs `--check --diff`:**
   * Remember that `--diff` alone **applies** changes; always pair it with `--check` when you only want a preview.

---

## Git Hygiene & Security Policy

### What Is Ignored vs. Tracked

* **Excluded via `.gitignore`:**
  * Private and public lab SSH keys (`ansible/keys/*`)
  * Any Vault password files (`*vault_pass*`, `.vault_pass*`)
  * Containerlab runtime state and backups (`clab-*/`, `*.clab.yml.bak`)
  * Ansible retry and cache files (`*.retry`, `.ansible/`, `__pycache__/`)
* **Tracked Intentionally:**
  * `ansible/keys/.gitkeep`: Git only tracks files, never empty directories. Keeping this empty placeholder (via `!ansible/keys/.gitkeep` in `.gitignore`) preserves the `ansible/keys/` folder structure on fresh clones without tracking keys.
  * `ansible/group_vars/db/vault.yml`: Encrypted with AES-256 (`$ANSIBLE_VAULT;1.1;AES256`), safe to version-control.

### Pre-Commit Security Check

Run before committing new changes:

```bash
git status -u
head -n 1 ansible/group_vars/db/vault.yml   # Must start with: $ANSIBLE_VAULT;1.1;AES256
```

---

## Teardown & Cleanup

When finished practicing for the day, stop and remove the lab containers cleanly:

```bash
cd /home/subodh/Documents/subodh/programming/network-lab
sudo containerlab destroy -t ansible-lab.clab.yml --cleanup
```

To rebuild everything fresh later, simply re-run `sudo containerlab deploy -t ansible-lab.clab.yml` and `cd ansible && ansible-playbook site.yml --ask-vault-pass`.

---

## Planned Next Steps

* **Containerlab Data-Plane Networking:** Add point-to-point `links:` between `ubuntu1`, `ubuntu2`, `rocky1`, and `alpine1` and automate interface addressing, routing, and reachability verification with Ansible.
* **Web Application Role (`roles/web`):** Deploy and template Nginx virtual hosts on `web` nodes with rolling updates (`serial: 1`) and `ansible-lint`.
* **Phase 2 — FreeBSD Node (`kind: freebsd`):** Enable host KVM virtualization (`/dev/kvm`), build the `vrnetlab` FreeBSD image, and extend `roles/common` to support FreeBSD's `pkg` manager alongside `apt`, `dnf`, and `apk`.