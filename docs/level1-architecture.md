# Level 1: Load-Balanced Multi-User Task Manager Architecture

## 1. Feasibility & Containerlab Adaptation

This project implements a 3-tier microservices application across four Containerlab nodes (**Alpine**, **Ubuntu x2**, and **Rocky Linux**) managed exclusively from a **Debian Linux** Ansible control node.

### Design Resolutions
| Requirement | Challenge in Containerlab | Implemented Solution |
| :--- | :--- | :--- |
| **Database Engine & Port** | Spec referenced `mysql` on port `5432` | Standardized on **MariaDB (MySQL-compatible) on TCP `3306`** (`rocky-db:3306`) using `PyMySQL`. |
| **Subnet Isolation (`internal: true`)** | Containerlab attaches all nodes to `mgmt-ansible-lab` (`172.30.30.0/24`) by default | Isolated `rocky1` with `network-mode: none` onto a private L2 bridge (`br-db`, `10.10.20.0/24`). Neither `alpine1` nor the Debian host has an L3 route to `rocky1`. |
| **Ansible Access to Isolated DB** | `rocky1` has no management IP (`172.30.30.x`) | Configured Ansible `ProxyJump` through `ubuntu1` (`172.30.30.11` -> `10.10.20.21`). |
| **Internal Name Resolution** | Custom Containerlab bridges do not populate Docker DNS | Ansible manages `/etc/hosts` across all nodes via a Jinja2 template (`alpine1`, `ubuntu1`, `ubuntu2`, `rocky-db`). |
| **No `systemd` / `OpenRC` (PID 1 = `sshd`)** | `systemctl` is unavailable inside containers | Ansible manages `nginx`, `gunicorn`, and `mariadbd` directly as background daemons with idempotent process checks. |
| **Persistent Database Storage** | Container filesystems reset on `containerlab destroy` | Bind-mounted host `./data/mariadb` to `/var/lib/mysql` on `rocky1`. |

---

## 2. Network Topology & IP Plan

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
          | (SSH ProxyJump via ubuntu1)         | 10.10.20.21 (eth1)
          + - - - - - - - - - - - - - > [ rocky1 (rocky-db) ]
                                        MariaDB :3306 (network-mode: none)
                                        Volume: ./data/mariadb -> /var/lib/mysql