"""LOCAL TESTING ONLY: load a GibLab `.project` file into an order of a local MES, as the
technologist's upload does, so the order gets a cutting map (kroy) to look at in the bot.

It runs INSIDE the MES api container and goes through MES's own loading path (the same
function the upload endpoint calls), so products, parts and routes are real:

    docker cp dev/demo_kroy.py mebelix-mes-system-api-1:/tmp/demo_kroy.py
    docker exec -e PYTHONPATH=/app/backend mebelix-mes-system-api-1 python /tmp/demo_kroy.py B-2026-014

The second argument is a `.project` path inside the container. It defaults to a sample that
ships with MES (`scripts/` is mounted into the local api container).

Where the map comes from:
  * a file optimised in GibLab carries its own map, and that one is used as is;
  * a file that is not optimised yet has none (all MES samples are like this). For those the
    script lays the parts out itself, row by row on 2750 x 1830 sheets. That layout is only
    something to look at: it is NOT what GibLab would produce.

It refuses to run unless MES has ENVIRONMENT=local, and it follows the upload rules: the
order must be with the technologist (not a draft) and still editable. Loading REPLACES the
order's products and parts with the ones in the file.
"""

import asyncio
import sys
from pathlib import Path

from app.api.routes.orders._common import _edit_block_reason
from app.api.routes.orders.files import load_project
from app.core.config import settings
from app.core.db import local_session
from app.models import Order
from app.models.enums import OrderStatus
from app.models.user import User
from app.services.giblab import ParseError, parse_project
from app.services.giblab.cutmap import CutmapResult, InstanceCell
from app.services.giblab.models import ParsedProject
from sqlalchemy import select

SAMPLE = "/app/scripts/oracles/fixtures/upakofka/namuna.project"
SHEET_L, SHEET_W, GAP = 2750.0, 1830.0, 4.0


def demo_layout(project: ParsedProject) -> CutmapResult:
    """Row-by-row placement of every copy of every sheet part. For looking at, not for cutting."""
    result = CutmapResult(model={"materials": [], "holes": {}})
    by_material: dict[str, list] = {}
    for part in project.all_parts:
        if part.material_name and part.length and part.width:
            by_material.setdefault(part.material_name, []).append(part)

    sheet_no = 0
    for material, parts in by_material.items():
        copies = []
        for part in parts:
            w, h, rot = part.length, part.width, False
            if w > SHEET_L or h > SHEET_W:
                w, h, rot = h, w, True
            if w > SHEET_L or h > SHEET_W:
                continue  # larger than a sheet either way: left off the map
            copies += [(part, w, h, rot)] * part.count
        copies.sort(key=lambda c: (-c[2], -c[1]))  # tallest first, so rows stay tight

        sheets: list[dict] = []
        x = y = row_h = 0.0
        for part, w, h, rot in copies:
            if sheets and x + w > SHEET_L:  # next row
                x, y, row_h = 0.0, y + row_h + GAP, 0.0
            if not sheets or y + h > SHEET_W:  # next sheet
                sheet_no += 1
                sheets.append({"no": sheet_no, "L": SHEET_L, "W": SHEET_W, "mult": 1, "parts": []})
                x = y = row_h = 0.0
            cells = sheets[-1]["parts"]
            cells.append(
                {
                    "cell": len(cells) + 1,
                    "x": x,
                    "y": y,
                    "w": w,
                    "h": h,
                    "id": part.file_part_id,
                    "key": part.key,
                    "num": part.label_num,
                    "name": part.name,
                    "rot": rot,
                    "waste": False,
                    "txt": part.txt,
                }
            )
            result.bindings.append(InstanceCell(part_key=part.key, pattern_no=sheet_no, cell_index=len(cells)))
            x, row_h = x + w + GAP, max(row_h, h)
        if sheets:
            result.model["materials"].append({"name": material, "sheets": sheets})
    return result


async def main(number: str, path: str) -> None:
    if settings.ENVIRONMENT.value != "local":
        sys.exit("Refusing to run: MES ENVIRONMENT is not 'local'.")
    file = Path(path)
    if not file.is_file():
        sys.exit(f"No such file in the container: {path}")
    content = file.read_bytes()
    try:
        project = parse_project(content)
    except ParseError as e:
        sys.exit(f"MES cannot read this file: {e}")
    extra = {}
    if project.generation == "template":
        extra["cutmap"] = demo_layout(project)
        sheets = sum(len(m["sheets"]) for m in extra["cutmap"].model["materials"])
        print(f"The file has no cutting map of its own; using a demo layout ({sheets} sheets).")

    async with local_session() as db:
        order = (
            await db.execute(select(Order).where(Order.number == number, Order.is_deleted == False))  # noqa: E712
        ).scalar_one_or_none()
        if order is None:
            sys.exit(f"No order {number}")
        if order.status == OrderStatus.DRAFT:
            sys.exit(f"{number} is still a draft: confirm it in MES first (the upload has the same rule).")
        if reason := await _edit_block_reason(db, order):
            sys.exit(f"{number} cannot take a new file: {reason}")
        user = (await db.execute(select(User).order_by(User.id))).scalars().first()
        result = await load_project(
            db,
            order,
            project,
            content,
            file.name,
            user_id=user.id if user else None,
            ip=None,
            message=f"Project fayl yuklandi (demo): {file.name}",
            **extra,
        )
        print(result.message)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else SAMPLE))
