# Multi-OS Ansible Practice Lab & Microservices Stack (Containerlab)

A production-style **Ansible** automation lab running on a **Debian Linux** control node managing a multi-OS fleet (**Ubuntu 24.04**, **Rocky Linux 9**, and **Alpine Linux 3.21**) orchestrated with **Containerlab** and **Docker**.

The repository progresses from foundational multi-OS configuration management (**Phase 1**) to a complete, network-isolated 3-tier microservices deployment (**Level 1: Multi-User Task Manager**) featuring Nginx Round-Robin load balancing, stateless Flask/Gunicorn REST APIs, and an air-gapped MariaDB database managed over an SSH bastion (`ProxyCommand`).


![lab 1 topology](docs/ansible-lab.svg)

---

## Table of Contents

1. [Architecture & Network Topology](#architecture--network-topology)
2. [Repository Directory Structure](#repository-directory-structure)
3. [Prerequisites](#prerequisites)
4. [Quickstart: Bootstrap From Scratch](#quickstart-bootstrap-from-scratch)
5. [Phase 1: Multi-OS Ansible Foundations](#phase-1-multi-os-ansible-foundations)
6. [Level 1: Load-Balanced Microservices Stack](#level-1-load-balanced-microservices-stack)
7. [Verification Suite (Isolation, Load Balancing & Persistence)](#verification-suite-isolation-load-balancing--persistence)
8. [Command Reference & Explanations](#command-reference--explanations)
9. [Real-World Gotchas & Troubleshooting](#real-world-gotchas--troubleshooting)
10. [Git Hygiene & Security Policy](#git-hygiene--security-policy)
11. [Teardown & Cleanup](#teardown--cleanup)
12. [Roadmap (Level 2 & Observability)](#roadmap-level-2--observability)

---

## Architecture & Network Topology

### Network Diagram

```text
                        [ Debian Host / Browser ]
                                   |
                         Host Port 80 -> :80
                                   |
                        +---------------------+
                        |       alpine1       |
                        |  Nginx Reverse Proxy|
                        |  Serves / (Static)  |
                        |  Proxies /api/ (RR) |
                        +---------------------+
                          | (eth0)         | (eth1)
           172.30.30.31   |                | 10.10.10.31
     [mgmt-ansible-lab]   |                |   [br-public: 10.10.10.0/24]
     (172.30.30.0/24)     |                +--------------------+
          |               |                |                    |
          |       172.30.30.11     10.10.10.11          10.10.10.12
          +-----> [ ubuntu1 ] <------------+                    |
          |       (Gunicorn :8000)                              |
          |               | 10.10.20.11 (eth2)                  |
          |               |                             [ ubuntu2 ]
          |               |                             (Gunicorn :8000)
          |               |                                     | 10.10.20.12 (eth2)
          |               +--------> [ br-db: 10.10.20.0/24 ] <-+
          |                                     |
          | (SSH ProxyCommand via ubuntu1)      | 10.10.20.21 (eth1)
          + - - - - - - - - - - - - - > [ rocky1 (rocky-db) ]
                                        MariaDB :3306 (network-mode: none)
                                        Volume: ./data/mariadb -> /var/lib/mysql
```

### Node & Addressing Matrix

| Node | Image & OS Family | Mgmt (`eth0`) | Public Tier (`br-public`) | Private DB Tier (`br-db`) | Ansible Group | Role & Exposed Ports |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `alpine1` | `clab-ansible-alpine:3.21` (`Alpine`) | `172.30.30.31` | `eth1`: `10.10.10.31` | *Isolated* | `edge` | Nginx static web + Round-Robin proxy (`80:80`) |
| `ubuntu1` | `clab-ansible-ubuntu:24.04` (`Debian`) | `172.30.30.11` | `eth1`: `10.10.10.11` | `eth2`: `10.10.20.11` | `web` | Flask/Gunicorn API (`:8000`) + SSH Jump Host |
| `ubuntu2` | `clab-ansible-ubuntu:24.04` (`Debian`) | `172.30.30.12` | `eth1`: `10.10.10.12` | `eth2`: `10.10.20.12` | `web` | Flask/Gunicorn API (`:8000`, canary host) |
| `rocky1` | `clab-ansible-rocky:9` (`RedHat`) | *None (`network-mode: none`)* | *Isolated* | `eth1`: `10.10.20.21` | `db` | Air-gapped MariaDB (`:3306`) + persistent volume |

### Core Design Choices

* **True Layer-3 Database Isolation:** `rocky1` runs with `network-mode: none` and attaches exclusively to `br-db` (`10.10.20.21/24`). Neither `alpine1` nor the Debian host has an IP route to `rocky1`.
* **SSH Bastion (`ProxyCommand`):** Ansible manages `rocky1` over `10.10.20.21` by tunneling SSH through `ubuntu1` (`172.30.30.11`).
* **Ansible-Managed `/etc/hosts`:** Because custom Containerlab bridges do not register in Docker DNS, `roles/common` manages `/etc/hosts` in place across all nodes (`alpine1`, `ubuntu1`, `ubuntu2`, `rocky-db`).
* **Daemon Supervision Without `systemd`:** Containers run `/usr/sbin/sshd -D -e` as PID 1 for fast startup; Ansible manages `nginx`, `gunicorn`, and `mariadbd` directly as idempotent background processes.
* **Persistent Database Volume:** Host `./data/mariadb` is bind-mounted to `/var/lib/mysql` on `rocky1` so data survives `containerlab destroy` and redeploys.

---

## Repository Directory Structure

```text
network-lab/
├── .gitignore                              # Excludes private SSH keys, vault pass files, clab-*/, & data/
├── README.md                               # Full lab guide, architecture, & command reference
├── ansible-lab.clab.yml                    # Containerlab topology (mgmt + br-public + br-db + binds)
├── docs/
│   └── level1-architecture.md              # Level 1 design resolutions, network diagram, & API contract
├── data/
│   └── mariadb/                            # Persistent MariaDB data directory (gitignored)
├── app/
│   ├── frontend/                           # Static SPA deployed to /var/www/task-frontend on alpine1
│   │   ├── index.html                      # Multi-user Task Manager UI with live backend footer badge
│   │   ├── style.css                       # Responsive dark-mode layout & ubuntu1/ubuntu2 badges
│   │   └── app.js                          # Fetch client for /api/tasks + live served_by updates
│   └── backend/                            # Stateless Flask API deployed to /opt/task-backend on web nodes
│       ├── app.py                          # REST endpoints (/api/health, /api/tasks) + auto-schema init
│       └── requirements.txt                # Flask, gunicorn, PyMySQL
└── ansible/
    ├── ansible.cfg                         # SSH pipelining, YAML output, nocows, auto_silent Python
    ├── inventory.yml                       # Static inventory with public_ip, db_ip, & rocky1 ProxyCommand
    ├── site.yml                            # Master playbook orchestrating common -> db -> web -> edge
    ├── images/
    │   ├── Dockerfile.ubuntu               # Ubuntu 24.04 + sshd + python3 + sudo + iproute2
    │   ├── Dockerfile.alpine               # Alpine 3.21  + sshd + python3 + sudo
    │   └── Dockerfile.rocky                # Rocky 9      + sshd + python3 + PyMySQL + mariadb-server
    ├── keys/
    │   └── .gitkeep                        # Preserves keys/ folder in Git; actual keys are gitignored
    ├── group_vars/
    │   ├── all.yml                         # Shared env, common_packages, & DB connection vars
    │   ├── web.yml                         # Web tier overrides (server_role, motd_border_char)
    │   ├── edge.yml                        # Edge tier overrides (server_role)
    │   └── db/
    │       ├── vars.yml                    # Readable DB vars referencing vaulted password
    │       └── vault.yml                   # AES-256 encrypted secrets (safe to commit)
    ├── host_vars/
    │   └── ubuntu2.yml                     # Host-specific override (web-canary)
    ├── playbooks/
    │   ├── 01-baseline.yml                 # Phase 1 standalone cross-OS baseline playbook
    │   └── 02-fleet-config.yml             # Phase 1 standalone Jinja2 template & handler playbook
    └── roles/
        ├── common/                         # Baseline packages, /etc/hosts, /opt/ops dirs, & /etc/motd
        ├── mariadb/                        # Persistent DB init, 10.10.20.21 binding, daemon, & DB user
        ├── backend/                        # Python venv, .env secrets (0600), & Gunicorn on :8000
        └── nginx/                          # Static frontend deploy & Round-Robin reverse proxy on :80
```

---

## Prerequisites

Verify your Debian Linux control node has Containerlab, Docker, and Ansible installed:

```bash
containerlab version
docker --version
ansible --version
```

### Optional: Fresh Control Node Setup

```bash
# Install Ansible cleanly via pipx
sudo apt update && sudo apt install -y pipx python3-venv sshpass
pipx ensurepath
exec $SHELL -l
pipx install --include-deps ansible

# Install Red Hat Ansible extension for VS Code
code --install-extension redhat.ansible
```

---

## Quickstart: Bootstrap From Scratch

Follow these steps after cloning the repository on any Linux machine.

### 1. Clone Repo & Generate Lab SSH Keys

```bash
git clone [https://github.com/tusuii/ansible-practice.git](https://github.com/tusuii/ansible-practice.git)
cd ansible-practice
mkdir -p data/mariadb

# Generate a passphrase-free ed25519 key dedicated to this lab
ssh-keygen -t ed25519 -f ansible/keys/clab_id_ed25519 -N "" -C "ansible-clab"
```

### 2. Build the Three Custom Container Images

Run from the repository root (`ansible` at the end sets the Docker build context so `COPY keys/clab_id_ed25519.pub` succeeds):

```bash
docker build -f ansible/images/Dockerfile.ubuntu -t clab-ansible-ubuntu:24.04 ansible
docker build -f ansible/images/Dockerfile.alpine -t clab-ansible-alpine:3.21 ansible
docker build -f ansible/images/Dockerfile.rocky  -t clab-ansible-rocky:9      ansible

# Confirm all three images exist locally
docker images "clab-ansible-*"
```

### 3. Create the Two Data-Plane Linux Bridges

Containerlab's `kind: bridge` nodes attach container veth pairs to Linux bridges in your host network namespace:

```bash
sudo ip link add name br-public type bridge 2>/dev/null || true
sudo ip link set br-public up

sudo ip link add name br-db type bridge 2>/dev/null || true
sudo ip link set br-db up

ip -br link show type bridge
```

### 4. Deploy the Containerlab Topology

```bash
sudo containerlab deploy -t ansible-lab.clab.yml
sudo containerlab inspect -t ansible-lab.clab.yml
```

*(Note: `rocky1` displays `N/A` under `IPv4/6 Address` because `network-mode: none` detaches it from `172.30.30.0/24`.)*

### 5. Run the Master Playbook (`site.yml`)

Move into `ansible/` so Ansible automatically loads `ansible/ansible.cfg`:

```bash
cd ansible
ansible-playbook site.yml --diff --ask-vault-pass
```

Once `PLAY RECAP` finishes with `failed=0`, open **`http://localhost`** in your browser.

---

## Phase 1: Multi-OS Ansible Foundations

Before building the microservices stack, the repository established core Ansible engineering patterns across `Debian`, `RedHat`, and `Alpine`:

* **Hardened `ansible.cfg`:** Enabled `pipelining = True`, SSH multiplexing (`ControlMaster=auto`, `ControlPersist=60s`), `become = False` by default (least privilege), `result_format = yaml`, and `nocows = 1`.
* **Variable Precedence Chain:** Verified precedence order across `/etc/lab-role` and `/etc/motd`:
  `roles/common/defaults/main.yml` → `group_vars/all.yml` → `group_vars/<group>.yml` → `host_vars/<host>.yml`
* **Cross-OS Package & Cache Handling:** Used `ansible_facts['os_family']` conditionals for `apt` and `apk` cache updates alongside `ansible.builtin.package` (`when: inventory_hostname != 'rocky1'`).
* **Ansible Vault (`group_vars/db/`):** Separated readable variables (`group_vars/db/vars.yml`) from AES-256 encrypted secrets (`group_vars/db/vault.yml`) using `no_log: true` on sensitive tasks.

---

## Level 1: Load-Balanced Microservices Stack

### Application Components

1. **Database Tier — `roles/mariadb` on `rocky1` (`10.10.20.21:3306`)**
   * Initializes `/var/lib/mysql` (backed by host `./data/mariadb`) via `mariadb-install-db` if empty.
   * Renders `/etc/my.cnf.d/lab-server.cnf` binding MariaDB strictly to `10.10.20.21:3306` with `utf8mb4`.
   * Starts `mariadbd-safe` in the background, creates database `taskdb`, and creates `taskuser` restricted to `10.10.20.%`.

2. **Backend Tier — `roles/backend` on `ubuntu1` & `ubuntu2` (`:8000`)**
   * Deploys `app/backend/app.py` and `requirements.txt` to `/opt/task-backend`.
   * Creates an isolated Python virtual environment (`/opt/task-backend/venv`) with `Flask`, `gunicorn`, and `PyMySQL`.
   * Writes database credentials into `/opt/task-backend/.env` with `0600` permissions (`no_log: true`).
   * Runs 2 Gunicorn workers bound to `0.0.0.0:8000`, automatically creating the `tasks` table on first request and returning `"served_by": "<hostname>"` on every JSON response.

3. **Edge Tier — `roles/nginx` on `alpine1` (`:80`)**
   * Deploys static files (`index.html`, `style.css`, `app.js`) to `/var/www/task-frontend`.
   * Renders `/etc/nginx/http.d/default.conf` using a Jinja2 loop over `groups['web']` (`ubuntu1:8000`, `ubuntu2:8000`) with default Round-Robin load balancing on `/api/`.
   * Validates config via `nginx -t` and reloads cleanly via handler.

### REST API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Verifies backend and MariaDB connectivity; returns `served_by` hostname |
| `GET` | `/api/tasks?user=<name>` | Lists all tasks or filters by active username |
| `POST` | `/api/tasks` | Creates a new task (`username`, `title`) |
| `PUT` | `/api/tasks/<id>` | Updates task `title` or toggles `status` (`pending` / `done`) |
| `DELETE` | `/api/tasks/<id>` | Deletes a task by ID |

---

## Verification Suite (Isolation, Load Balancing & Persistence)

### 1. Prove Bastion SSH & Layer-3 Network Isolation

Run from `ansible/`:

```bash
# 1. Confirm Ansible reaches all 4 nodes (including rocky1 via ubuntu1 ProxyCommand)
ansible all -m ansible.builtin.ping --ask-vault-pass

# 2. Prove rocky1 (10.10.20.21) is unreachable from the Debian host (expect 100% packet loss)
ping -c 2 -W 1 10.10.20.21 || echo "PASS: rocky1 unreachable from Debian host"

# 3. Prove rocky1 is unreachable from alpine1, but reachable from ubuntu1 & ubuntu2
ansible edge -m ansible.builtin.shell -a "ping -c 2 -W 1 10.10.20.21 || echo 'PASS: rocky1 unreachable from alpine1'"
ansible web -m ansible.builtin.shell -a "ping -c 2 -W 1 10.10.20.21"
```

### 2. Verify Round-Robin Load Balancing

```bash
for i in 1 2 3 4 5 6; do
  curl -s http://localhost/api/health
  echo ""
done
```

### 3. Verify Web UI CRUD & Host Volume Persistence

1. Open **`http://localhost`** in a browser.
2. Create tasks under multiple usernames (e.g., `subodh`, `sneha`), toggle **Done**, **Edit** titles, **Delete** tasks, and click **Refresh (Test LB)** to watch the footer badge alternate between **`ubuntu1`** and **`ubuntu2`**.
3. Confirm MariaDB table files exist on your Debian host volume:
   ```bash
   ls -la /home/subodh/Documents/subodh/programming/network-lab/data/mariadb/taskdb
   ```

---

## Command Reference & Explanations

| Command / Flag | What It Does |
| :--- | :--- |
| `sudo containerlab deploy -t ansible-lab.clab.yml` | Creates `mgmt-ansible-lab`, wires veth pairs to `br-public` and `br-db`, mounts `./data/mariadb`, and boots all 4 containers. |
| `sudo containerlab inspect -t ansible-lab.clab.yml` | Displays running container names, images, states, and management IPs. |
| `sudo containerlab destroy -t ansible-lab.clab.yml --cleanup` | Stops and removes all lab containers and runtime artifacts while preserving `./data/mariadb`. |
| `ansible-playbook site.yml --diff --ask-vault-pass` | Runs all 4 tiers (`baseline`, `db`, `backend`, `nginx`) and prints unified file/template diffs. |
| `ansible-playbook site.yml --tags backend --ask-vault-pass` | Runs only the Flask/Gunicorn deployment role on `ubuntu1` and `ubuntu2`. |
| `ansible-playbook site.yml --check --diff --ask-vault-pass` | Dry-run preview showing predicted changes without modifying containers. |
| `ansible-vault view group_vars/db/vault.yml` | Decrypts and prints vaulted secrets to stdout without writing plaintext to disk. |

---

## Real-World Gotchas & Troubleshooting

1. **Docker Subnet Pool Overlap (`172.20.20.0/24`):**
   * *Fix:* Defined a dedicated `172.30.30.0/24` subnet under `mgmt:` in `ansible-lab.clab.yml`.
2. **Duplicate Host Bridge Endpoint Names in Containerlab:**
   * *Symptom:* `Root network namespace endpoint "port1" defined by multiple nodes [br-db, br-public].`
   * *Fix:* Used unique host-side interface names per bridge (`br-public:pub-p1..3` and `br-db:db-p1..3`).
3. **Editing Bind-Mounted `/etc/hosts` Inside Containers (`EBUSY`):**
   * *Symptom:* `Device or resource busy` during Ansible's atomic temp-file rename onto `/etc/hosts`.
   * *Fix:* Added `unsafe_writes: true` to `ansible.builtin.blockinfile` so `/etc/hosts` updates in place.
4. **Air-Gapped `rocky1` Package Queries (`network-mode: none`):**
   * *Symptom:* `dnf` failed trying to resolve `mirrors.rockylinux.org`.
   * *Fix:* Baked `mariadb-server`, `python3-PyMySQL`, `git`, `jq`, and `tree` into `Dockerfile.rocky` and added `when: inventory_hostname != 'rocky1'` to the common package task.
5. **Alpine Mirror Stalls & Stale APK Locks:**
   * *Fix:* Configured `https://mirrors.edge.kernel.org/alpine/v3.21/...` in `roles/common` before running `apk` cache updates. If an interrupted run leaves a lock behind, clear it with `ansible edge -b -m shell -a "pkill -9 apk || true; rm -f /lib/apk/db/lock"`.
6. **Slow PyPI Downloads Hitting Default 15s `pip` Timeout:**
   * *Fix:* Configured `extra_args: "--timeout 120 --retries 5"` with task-level retries on `ansible.builtin.pip`.
7. **Nginx `worker_processes auto` Round-Robin Behavior:**
   * *Observation:* Fresh `curl` connections initially hit `ubuntu1` several times before rotating to `ubuntu2`.
   * *Explanation:* Alpine's default `worker_processes auto;` spawns one worker per host CPU thread, and each worker tracks its own independent round-robin pointer starting at `ubuntu1`. Browser HTTP/1.1 keep-alive connections (or `worker_processes 1;`) alternate strictly on every refresh.

---

## Git Hygiene & Security Policy

* **Excluded via `.gitignore`:**
  * Lab SSH keys (`ansible/keys/*`, keeping `ansible/keys/.gitkeep`)
  * Vault password files (`*vault_pass*`, `.vault_pass*`)
  * Containerlab runtime state (`clab-*/`, `*.clab.yml.bak`)
  * Persistent local database files (`data/`)
* **Committed Safely:**
  * `ansible/group_vars/db/vault.yml` is AES-256 encrypted (`$ANSIBLE_VAULT;1.1;AES256`) and safe to track in Git.

---

## Teardown & Cleanup

```bash
cd /home/subodh/Documents/subodh/programming/network-lab
sudo containerlab destroy -t ansible-lab.clab.yml --cleanup
```

---

## Roadmap (Level 2 & Observability)

* **Level 2A — Lightweight Native Multi-OS Extension (No KVM/VM Overhead):** Expand the inventory and `roles/common` to support a 4th native container OS family (such as **Void Linux** with `xbps` or **openSUSE Leap** with `zypper`) alongside `Debian`, `RedHat`, and `Alpine`.
* **Level 2B — Observability Stack:** Deploy metrics collection and dashboards across the fleet (Prometheus/Node Exporter + Nginx/MariaDB/Flask health & latency scraping + Grafana).
* **Level 2C — Zero-Downtime Rolling Updates (`serial: 1`):** Health-gated backend rollouts across `ubuntu1` and `ubuntu2`.