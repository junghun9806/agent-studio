"""Print a local Markdown view of the active deployment's Studio proposals."""
import argparse
from .improve import DATA, Service, call
from backend.workshop import Catalog, ROLES, render
from backend.runtime import Runtime, Problem
from backend.i18n import tr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query",nargs="?",default="")
    parser.add_argument("--role",choices=ROLES)
    parser.add_argument("--status",choices=["active","draft","inactive","idle","unused"])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--show",metavar="REVISION")
    mode.add_argument("--apply",metavar="REVISION")
    args = parser.parse_args()
    if args.show or args.apply:
        if not args.role or args.query or args.status:
            parser.error("Choose --role and one revision only.")
        rt = Runtime(DATA/"studio.sqlite3")
        catalog = Catalog(rt.folder(),args.role)
        if args.show:
            print(render(catalog.revision(args.show)[0]))
        else:
            with rt.lock():
                if rt.folder()!=catalog.folder or rt.current():
                    raise ValueError("Check the deployment and wait for running jobs to finish.")
                catalog.apply(args.apply)
            print(tr("Activated","활성화 완료"),args.apply)
        return
    service = Service(DATA/"studio.sqlite3")
    print(tr("# Studio skill catalog","# Studio 스킬 목록"))
    print(tr("\n| Role | Status | Skill | When to use | Tags | Reads | Idle days | Revision |",
             "\n| 역할 | 상태 | 스킬 | 사용 조건 | 검색어 | 읽기 | 미사용 일수 | 버전 |"))
    print("|---|---|---|---|---|---:|---:|---|")
    count = 0
    for role in ([args.role] if args.role else ROLES):
        offset = 0
        while offset is not None:
            page = call(service,"openclaw_workshop_search",role=role,query=args.query,offset=offset)
            for row in page["skills"]:
                states = [row["status"]]
                if row["review_idle"]:
                    states.append("idle")
                if row["status"]=="active" and not row["reads"]:
                    states.append("unused")
                if args.status and args.status not in states:
                    continue
                count += 1
                values = [role,", ".join(states),row["name"],row["trigger"],", ".join(row["tags"]),
                          row["reads"],row["idle_days"],row["revision"]]
                print("| "+" | ".join(str(v).replace("|",r"\|") for v in values)+" |")
            offset = page["next_offset"]
    print(tr("\nMatching revisions","\n일치한 버전 수"),count)


if __name__=="__main__":
    try:
        main()
    except (ValueError,Problem,OSError) as error:
        raise SystemExit(str(error)) from None
