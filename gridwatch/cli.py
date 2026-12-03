"""python -m gridwatch.cli add-site --name "Sharma Kirana" --address "..." --discom "..." --consumer-no "..." """
import argparse

from .config import get_settings
from .db import DB


def main():
    p = argparse.ArgumentParser(prog="gridwatch")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-site")
    a.add_argument("--name", required=True)
    a.add_argument("--address", default="")
    a.add_argument("--discom", default="")
    a.add_argument("--consumer-no", default="")
    a.add_argument("--telegram-chat-id", default="")
    sub.add_parser("list-sites")
    args = p.parse_args()
    db = DB(get_settings().db_path)
    if args.cmd == "add-site":
        sid, token = db.add_site(args.name, args.address, args.discom, args.consumer_no, args.telegram_chat_id)
        print(f"site_id={sid}\ndevice_token={token}\nPut this token in the device firmware.")
    else:
        for s in db.sites():
            print(s["id"], s["name"], s["discom"], s["alert_state"])


if __name__ == "__main__":
    main()
