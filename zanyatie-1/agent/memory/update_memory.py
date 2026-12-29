#!/usr/bin/env python3
"""Записывает итог задачи в журнал и при необходимости обновляет факт."""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

DIR = Path(__file__).resolve().parent


def main():
    for stream in (sys.stdout,sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError,ValueError):
            pass
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--task",required=True,help="коротко: что за задача")
    p.add_argument("--result",required=True,help="результат или причина остановки")
    p.add_argument("--status",choices=["готово","остановлено","ошибка"],default="готово")
    p.add_argument("--subject",default="")
    p.add_argument("--class",dest="cls",default="")
    p.add_argument("--demo",action="store_true",help="учебная задача на вымышленных данных")
    p.add_argument("--key",help="название устойчивого факта, например «6-Демо: печать»")
    p.add_argument("--fact",help="значение устойчивого факта")
    a=p.parse_args()
    if bool(a.key) != bool(a.fact):
        p.error("--key и --fact указываются вместе")
    if a.fact and a.demo:
        p.error("Учебная задача не должна менять постоянные факты учителя")

    clean=lambda s:" ".join(s.split())
    now=datetime.now().astimezone().isoformat(timespec="seconds")
    entry={"time":now,"task":clean(a.task),"status":a.status,"result":clean(a.result)}
    if a.subject: entry["subject"]=clean(a.subject)
    if a.cls: entry["class"]=clean(a.cls)
    if a.demo: entry["demo"]=True

    if a.fact:
        key=clean(a.key).replace("**","")
        value=clean(a.fact)
        path=DIR/"FACT.md"
        lines=path.read_text(encoding="utf-8").splitlines()
        prefix=f"- **{key}:**"
        new=f"{prefix} {value} _(обновлено {now[:10]})_"
        for i,l in enumerate(lines):
            if l.startswith(prefix):
                lines[i]=new
                break
        else:
            if "## Заметки учителя" not in lines:
                lines += ["","## Заметки учителя"]
            idx=lines.index("## Заметки учителя")
            lines.insert(idx+1,new)
        path.write_text("\n".join(lines)+"\n",encoding="utf-8")

    with open(DIR/"JOURNAL.jsonl","a",encoding="utf-8") as f:
        f.write(json.dumps(entry,ensure_ascii=False)+"\n")
    print("Память обновлена.")


if __name__=="__main__":
    main()
