#!/usr/bin/env python3
"""支持者榜单自助登记：解析 GitHub Issue 表单并更新 assets/data/donations.json。

由 .github/workflows/donation-sync.yml 调用，也可在本地测试：

    python3 tools/donation_sync.py parse --body-file body.md --number 12 --login someone --out entry.json
    python3 tools/donation_sync.py merge --data assets/data/donations.json --entry entry.json
    python3 tools/donation_sync.py set-verified --data assets/data/donations.json --issue 12 --value true
    python3 tools/donation_sync.py remove --data assets/data/donations.json --issue 12

校验失败时向 stderr 输出可直接展示给捐赠者的中文提示，并以非零状态退出。
"""
import argparse
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

TZ = timezone(timedelta(hours=8))
MAX_NAME = 24
MAX_MESSAGE = 60
MAX_AMOUNT = 99999.0
MAX_AGE_DAYS = 1095
URL_PATTERN = re.compile(r"(https?://|www\.)", re.IGNORECASE)
DEFAULT_NOTE = "榜单由支持者自助登记，提交后自动更新；如需修改或下榜，可在仓库提 Issue。"


class ValidationError(Exception):
    """可直接展示给捐赠者的错误提示。"""


def today():
    return datetime.now(TZ).date()


def parse_sections(body):
    """把 Issue 表单正文拆成 {标题: 内容}。"""
    sections = {}
    heading = None
    lines = []
    for line in (body or "").splitlines():
        match = re.match(r"^###\s+(.+?)\s*$", line)
        if match:
            if heading is not None:
                sections[heading] = "\n".join(lines).strip()
            heading = match.group(1)
            lines = []
        elif heading is not None:
            lines.append(line)
    if heading is not None:
        sections[heading] = "\n".join(lines).strip()
    return sections


def pick(sections, keyword):
    for title, value in sections.items():
        if keyword in title:
            return value
    return ""


def clean_text(value):
    value = (value or "").strip()
    if value in {"_No response_", "_No response._", "-", "无", "none", "None"}:
        return ""
    return value.strip()


def validate_name(raw):
    name = clean_text(raw)
    if not name:
        raise ValidationError("请填写昵称。")
    if len(name) > MAX_NAME:
        raise ValidationError(f"昵称最多 {MAX_NAME} 个字符，当前 {len(name)} 个。")
    if URL_PATTERN.search(name) or "\n" in name or "`" in name:
        raise ValidationError("昵称不能包含链接或代码符号。")
    return name


def validate_amount(raw):
    text = clean_text(raw).replace("￥", "").replace("¥", "").replace("元", "").replace(",", "").strip()
    if not text:
        raise ValidationError("请填写赞助金额。")
    try:
        amount = float(text)
    except ValueError:
        raise ValidationError("金额请填写数字，例如 10 或 10.5。")
    if amount <= 0:
        raise ValidationError("金额需要大于 0。")
    if amount > MAX_AMOUNT:
        raise ValidationError(f"单笔金额不能超过 {MAX_AMOUNT:.0f} 元，如有特殊情况请在 Issue 中说明。")
    return round(amount, 2)


def validate_date(raw):
    text = clean_text(raw)
    if not text:
        return today().isoformat()
    try:
        value = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("日期请使用 2026-12-22 这样的格式。")
    if value > today():
        raise ValidationError("日期不能晚于今天。")
    if (today() - value).days > MAX_AGE_DAYS:
        raise ValidationError("日期太久远，请确认后重新填写。")
    return value.isoformat()


def validate_message(raw):
    message = clean_text(raw)
    if len(message) > MAX_MESSAGE:
        raise ValidationError(f"留言最多 {MAX_MESSAGE} 个字符，当前 {len(message)} 个。")
    if URL_PATTERN.search(message):
        raise ValidationError("留言不能包含链接。")
    return message.replace("\n", " ").strip()


def parse_issue(body, number, login):
    sections = parse_sections(body)
    if not sections:
        raise ValidationError("未识别到表单内容，请使用「赞助登记」模板提交。")
    anonymous_raw = clean_text(pick(sections, "匿名"))
    anonymous = bool(re.search(r"\[[xX]\]", anonymous_raw))
    return {
        "issue": int(number),
        "name": validate_name(pick(sections, "昵称")),
        "amount": validate_amount(pick(sections, "金额")),
        "date": validate_date(pick(sections, "日期")),
        "message": validate_message(pick(sections, "留言")),
        "anonymous": anonymous,
        "verified": False,
        "github": (login or "").strip()[:40],
    }


def load_data(path):
    path = Path(path)
    if not path.exists():
        return {"updatedAt": today().isoformat(), "currency": "CNY", "note": DEFAULT_NOTE, "donors": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValidationError(f"榜单数据文件无法读取：{exc}")
    if not isinstance(data, dict):
        raise ValidationError("榜单数据格式错误。")
    data.setdefault("currency", "CNY")
    data.setdefault("note", DEFAULT_NOTE)
    if not isinstance(data.get("donors"), list):
        data["donors"] = []
    return data


def save_data(path, data):
    donors = [d for d in data["donors"] if isinstance(d, dict) and float(d.get("amount") or 0) > 0]
    donors.sort(key=lambda d: (-float(d.get("amount") or 0), str(d.get("date") or "")), reverse=False)
    donors.sort(key=lambda d: float(d.get("amount") or 0), reverse=True)
    data["donors"] = donors
    data["updatedAt"] = today().isoformat()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def merge_entry(path, entry):
    data = load_data(path)
    data["donors"] = [d for d in data["donors"] if d.get("issue") != entry["issue"]]
    data["donors"].append(entry)
    save_data(path, data)
    return len(data["donors"])


def set_verified(path, issue, value):
    data = load_data(path)
    issue = int(issue)
    found = False
    for donor in data["donors"]:
        if donor.get("issue") == issue:
            donor["verified"] = bool(value)
            found = True
    if not found:
        raise ValidationError(f"榜单中没有编号为 #{issue} 的登记记录。")
    save_data(path, data)
    return found


def remove_entry(path, issue):
    data = load_data(path)
    issue = int(issue)
    before = len(data["donors"])
    data["donors"] = [d for d in data["donors"] if d.get("issue") != issue]
    if len(data["donors"]) == before:
        raise ValidationError(f"榜单中没有编号为 #{issue} 的登记记录。")
    save_data(path, data)
    return before - len(data["donors"])


def main():
    parser = argparse.ArgumentParser(description="支持者榜单自助登记同步工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_parse = sub.add_parser("parse", help="解析 Issue 表单并输出榜单条目")
    p_parse.add_argument("--event", help="GitHub 事件 JSON 路径")
    p_parse.add_argument("--body-file", help="Issue 正文文件（本地测试用）")
    p_parse.add_argument("--number", type=int, default=0)
    p_parse.add_argument("--login", default="")
    p_parse.add_argument("--out", required=True)

    p_merge = sub.add_parser("merge", help="把条目合并进榜单数据")
    p_merge.add_argument("--data", required=True)
    p_merge.add_argument("--entry", required=True)

    p_verify = sub.add_parser("set-verified", help="标记核实状态")
    p_verify.add_argument("--data", required=True)
    p_verify.add_argument("--issue", type=int, required=True)
    p_verify.add_argument("--value", required=True, choices=["true", "false"])

    p_remove = sub.add_parser("remove", help="从榜单移除一条登记")
    p_remove.add_argument("--data", required=True)
    p_remove.add_argument("--issue", type=int, required=True)

    args = parser.parse_args()
    try:
        if args.command == "parse":
            if args.event:
                event = json.loads(Path(args.event).read_text(encoding="utf-8"))
                issue = event.get("issue") or {}
                body = issue.get("body") or ""
                number = issue.get("number") or 0
                login = ((issue.get("user") or {}).get("login")) or ""
            else:
                body = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else ""
                number, login = args.number, args.login
            if not number:
                raise ValidationError("缺少 Issue 编号。")
            entry = parse_issue(body, number, login)
            Path(args.out).write_text(json.dumps(entry, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"parsed issue #{entry['issue']} amount={entry['amount']} anonymous={entry['anonymous']}")
        elif args.command == "merge":
            entry = json.loads(Path(args.entry).read_text(encoding="utf-8"))
            count = merge_entry(args.data, entry)
            print(f"board updated: issue #{entry['issue']} total_entries={count}")
        elif args.command == "set-verified":
            set_verified(args.data, args.issue, args.value == "true")
            print(f"issue #{args.issue} verified={args.value}")
        elif args.command == "remove":
            remove_entry(args.data, args.issue)
            print(f"issue #{args.issue} removed")
    except ValidationError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
