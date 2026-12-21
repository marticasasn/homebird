import argparse
import json
import tomllib
from pathlib import Path

from .engine import draft, render


def cli(argv):
    parser = argparse.ArgumentParser(prog="homebird video")
    commands = parser.add_subparsers(dest="action", required=True)
    caps = commands.add_parser("capabilities")
    caps.add_argument("--config", type=Path)
    first = commands.add_parser("draft")
    first.add_argument("files", nargs="+")
    first.add_argument("-o", type=Path, default=Path("reel.json"))
    first.add_argument("--srt")
    first.add_argument("--model")
    first.add_argument("--config", type=Path)
    first.add_argument("--music")
    first.add_argument("--title", default="")
    for name in ("preview", "render"):
        sub = commands.add_parser(name)
        sub.add_argument("project", type=Path)
        sub.add_argument("-o", default=name+".mp4")
    args = parser.parse_args(argv)
    try:
        if args.action == "capabilities":
            from .capabilities import capabilities
            cfg = tomllib.loads(args.config.read_text()) if args.config else {}
            print(json.dumps(capabilities(cfg.get("video", {}))))
            return
        if args.action == "draft":
            create(args)
        else:
            project = json.loads(args.project.read_text(encoding="utf8"))
            print(render(project, args.o, args.action == "preview",
                         progress=lambda v: print(f"\r{v:.0%}", end=" ", flush=True)))
    except KeyboardInterrupt:
        parser.exit(130, "Cancelado\n")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc) if isinstance(exc, ValueError) else
                     "Revisa el proyecto, los archivos y que el destino esté libre.")


def create(args):
    from .plan import validate
    model = args.model
    if args.config:
        cfg = tomllib.loads(args.config.read_text(encoding="utf8"))
        model = model or cfg.get("video", {}).get("model")
    if args.o.exists():
        raise ValueError("El proyecto ya existe")
    sheet = args.o.with_suffix(".jpg")
    project = draft(args.files, sheet, args.srt, model)
    plan = project["plan"]
    plan["title"] = args.title
    if args.music:
        plan["music"] = dict(file=str(Path(args.music).resolve(strict=True)), volume=.2, ducking=True)
    validate(plan, {f: i["duration"] for f, i in project["sources"].items()})
    with args.o.open("x", encoding="utf8") as file:
        json.dump(project, file, indent=2, ensure_ascii=False)
    print(args.o, sheet)
