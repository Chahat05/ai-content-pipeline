#!/usr/bin/env python3
"""Mirror a finished render folder into a Google Drive upload queue (drafts -> scheduled -> posted).

Uses the Google Workspace CLI (`gws`), already authenticated for the account you want to write to.
Folder IDs come from config.yaml (drive.folders.*), which reads them from env vars, never from code.

Usage:
  python -m src.upload.drive_sync <drafts|scheduled|posted> <render_folder> "<subfolder name>"
    e.g. scheduled out/reel_b "2027-01-02 0830 topic-slug"

Uploads reel.mp4 (or slide_*.jpg), cover.jpg and caption.txt into a new subfolder of the chosen state.
If the same render folder was synced before, its Drive folder is MOVED (re-parented) instead of re-uploaded.
Local state map (gitignored): drive.state_file  {slug: {"id": folder_id, "state": ..., "name": ...}}.
"""
import glob, json, os, subprocess, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
from src.common import config  # noqa: E402


def gws(args):
    r = subprocess.run(["gws", "drive"] + args, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr or r.stdout)
    return json.loads(r.stdout) if r.stdout.strip().startswith("{") else r.stdout


def main(state, folder, name):
    cfg = config.load()
    folders = config.get(cfg, "drive.folders", {})
    if not folders.get(state):
        sys.exit(f"drive.folders.{state} is empty: set its env var (see config.example.yaml)")
    sp = os.path.join(config.ROOT, config.get(cfg, "drive.state_file", ".state/drive_state.json"))
    os.makedirs(os.path.dirname(sp), exist_ok=True)
    S = json.load(open(sp)) if os.path.exists(sp) else {}
    folder = folder.rstrip("/"); slug = os.path.basename(folder); parent = folders[state]
    if slug in S:
        cur = S[slug]; old = folders[cur["state"]]
        gws(["files", "update", "--params", json.dumps({"fileId": cur["id"], "addParents": parent, "removeParents": old, "fields": "id"}),
             "--json", json.dumps({"name": name})])
        S[slug] = {"id": cur["id"], "state": state, "name": name}
        print("moved", slug, "->", state)
    else:
        fid = gws(["files", "create", "--params", '{"fields":"id"}', "--json",
                   json.dumps({"name": name, "mimeType": "application/vnd.google-apps.folder", "parents": [parent]})])["id"]
        files = [f for f in [f"{folder}/reel.mp4", f"{folder}/cover.jpg", f"{folder}/caption.txt"] if os.path.exists(f)]
        files += sorted(glob.glob(f"{folder}/slide_*.jpg"))
        for f in files:
            gws(["+upload", f, "--parent", fid])
        S[slug] = {"id": fid, "state": state, "name": name}
        print("uploaded", slug, len(files), "files ->", state)
    json.dump(S, open(sp, "w"), indent=1)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:4])
