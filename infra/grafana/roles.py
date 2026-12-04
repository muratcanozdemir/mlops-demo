#!/usr/bin/env python3
"""Set up the four Grafana roles: admin, finance, scientist, po (stdlib only).

  GRAFANA_ADMIN_PASSWORD=... infra/grafana/roles.py sync
  GRAFANA_ADMIN_PASSWORD=... infra/grafana/roles.py add-user jane scientist

Grafana OSS has no custom roles, so each role is a team with folder permissions
(admin members also get the organisation role Admin). `sync` is idempotent and
replaces the permissions of the managed folders. GRAFANA_URL defaults to
http://localhost:3000 (kind: port 13000). add-user asks for the new user's
password, or reads NEW_USER_PASSWORD.

Folder permissions limit which dashboards a user sees, not which data sources
they can query: per-data-source permissions need Grafana Enterprise.
"""
import argparse
import base64
import getpass
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

VIEW, EDIT = 1, 2
ROLES = ("admin", "finance", "scientist", "po")
# Folder title -> team -> permission. Organisation admins always have full access.
FOLDERS = {
    "MLOps": {"admin": EDIT, "scientist": EDIT, "po": VIEW},
    "Cluster": {"admin": EDIT, "finance": VIEW, "scientist": VIEW},
}


def api(method, path, body=None):
    url = os.environ.get("GRAFANA_URL", "http://localhost:3000").rstrip("/") + path
    auth = f"{os.environ.get('GRAFANA_ADMIN_USER', 'admin')}:{os.environ['GRAFANA_ADMIN_PASSWORD']}"
    req = urllib.request.Request(
        url, method=method, data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Basic " + base64.b64encode(auth.encode()).decode()})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as err:
        sys.exit(f"{method} {path}: {err.code} {err.read().decode(errors='replace')}")


def team_id(name):
    found = api("GET", "/api/teams/search?" + urllib.parse.urlencode({"name": name}))["teams"]
    if found:
        return found[0]["id"]
    return api("POST", "/api/teams", {"name": name})["teamId"]


def sync():
    teams = {role: team_id(role) for role in ROLES}
    folders = {f["title"]: f["uid"] for f in api("GET", "/api/folders?limit=1000")}
    missing = sorted(set(FOLDERS) - set(folders))
    if missing:
        sys.exit(f"folders not provisioned yet: {', '.join(missing)} (restart Grafana)")
    for title, grants in FOLDERS.items():
        items = [{"teamId": teams[role], "permission": level} for role, level in grants.items()]
        api("POST", f"/api/folders/{folders[title]}/permissions", {"items": items})
        print(f"{title}: " + ", ".join(f"{r}={'edit' if p == EDIT else 'view'}" for r, p in grants.items()))


def add_user(login, role):
    """Create the user if needed and make `role` their only one of the four."""
    teams = {r: team_id(r) for r in ROLES}
    found = [u for u in api("GET", "/api/org/users") if u["login"] == login]
    if found:
        user_id = found[0]["userId"]
    else:
        password = os.environ.get("NEW_USER_PASSWORD") or getpass.getpass(f"password for {login}: ")
        user_id = api("POST", "/api/admin/users",
                      {"name": login, "login": login, "password": password})["id"]
    api("PATCH", f"/api/org/users/{user_id}", {"role": "Admin" if role == "admin" else "Viewer"})
    for name, tid in teams.items():
        member = any(m["userId"] == user_id for m in api("GET", f"/api/teams/{tid}/members"))
        if name == role and not member:
            api("POST", f"/api/teams/{tid}/members", {"userId": user_id})
        elif name != role and member:
            api("DELETE", f"/api/teams/{tid}/members/{user_id}")
    print(f"{login}: {role}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("sync")
    add = sub.add_parser("add-user")
    add.add_argument("login")
    add.add_argument("role", choices=ROLES)
    args = ap.parse_args()
    if not os.environ.get("GRAFANA_ADMIN_PASSWORD"):
        sys.exit("set GRAFANA_ADMIN_PASSWORD")
    if args.command == "sync":
        sync()
    else:
        add_user(args.login, args.role)


if __name__ == "__main__":
    main()
