import base64
import html
import math
import re
from collections import defaultdict, deque

_UNSUPPORTED_DIAGRAMS = (
    "sequencediagram", "classdiagram", "statediagram", "erdiagram",
    "gantt", "pie", "gitgraph", "journey", "mindmap", "timeline", "xychart-beta",
)

_IGNORED_PREFIXES = ("style ", "classdef ", "class ", "linkstyle ", "click ", "direction ")

_HEADER_RE = re.compile(r"^(?:flowchart|graph)\s+(TD|TB|BT|LR|RL)\b", re.IGNORECASE)
_SUBGRAPH_RE = re.compile(
    r'^subgraph\s+(?:([A-Za-z0-9_.-]+)\s*\[([^\]]*)\]|"([^"]*)"|(.+))$',
    re.IGNORECASE,
)

# Edge operator regex matching inline-labeled and plain operators (longest first)
_EDGE_OP_RE = re.compile(
    r"""
    (?P<inline_lbl>
        --\s+(?P<il_solid>[^-\n]+?)\s+--[->]?
        | -\.\s+(?P<il_dot>[^.\n]+?)\s+\.->?
        | ==\s+(?P<il_thick>[^=\n]+?)\s+==>?
    )
    | (?P<op>
        <-->|<-\.->|<==>
        |-->|-\.->|==>
        |---|-\.-|===
        |--|-\.|==
    )
    (?:\s*\|\s*(?P<pipe_lbl>[^|\n]*)\s*\|)?
    """,
    re.VERBOSE,
)

# Node token: id followed optionally by one of the Mermaid shape brackets
_NODE_SHAPE_PATTERNS = (
    ("stadium", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\(\[([^\]]*)\]\)\s*")),
    ("cylinder", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\[\(([^)]*)\)\]\s*")),
    ("subroutine", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\[\[([^\]]*)\]\]\s*")),
    ("circle", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\(\(([^)]*)\)\)\s*")),
    ("diamond", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\{([^}]*)\}\s*")),
    ("rounded", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\(([^)]*)\)\s*")),
    ("rect", re.compile(r"^([A-Za-z0-9_.:-]+)\s*\[([^\]]*)\]\s*")),
    ("bare", re.compile(r"^([A-Za-z0-9_.:-]+)(?:\s*:::[A-Za-z0-9_-]+)?\s*")),
)


def _clean_label(raw):
    s = (raw or "").strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1]
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.IGNORECASE)
    s = s.replace("\\n", "\n")
    return s.strip()


def _parse_node_token(text):
    """Parse one node (optionally shaped) from start of text; return (id, label, shape, rest) or None."""
    s = text.lstrip()
    if not s:
        return None
    for shape, pat in _NODE_SHAPE_PATTERNS:
        m = pat.match(s)
        if m:
            nid = m.group(1)
            raw_lbl = m.group(2) if m.lastindex and m.lastindex >= 2 else ""
            # Consume optional :::className suffix
            rest = s[m.end():]
            rest = re.sub(r"^:::[A-Za-z0-9_-]+\s*", "", rest)
            if shape == "bare":
                return nid, None, None, rest
            return nid, _clean_label(raw_lbl), shape, rest
    return None


def _split_top_level_edges(line):
    """Split a Mermaid line into alternating node-group strings and edge descriptors."""
    segments = []
    edges = []
    pos = 0
    in_quote = None
    b_depth = 0  # (), [], {}
    length = len(line)
    seg_start = 0

    while pos < length:
        ch = line[pos]
        if in_quote:
            if ch == in_quote and (pos == 0 or line[pos - 1] != "\\"):
                in_quote = None
            pos += 1
            continue
        if ch in ('"', "'"):
            in_quote = ch
            pos += 1
            continue
        if ch in "([{":
            b_depth += 1
            pos += 1
            continue
        if ch in ")]}":
            b_depth = max(0, b_depth - 1)
            pos += 1
            continue

        if b_depth == 0:
            m = _EDGE_OP_RE.match(line, pos)
            if m and pos > seg_start and line[seg_start:pos].strip():
                # Avoid matching single '--' inside a node ID like 'my--id'
                if m.group("op") in ("--", "-.", "==") and (pos == 0 or not line[pos - 1].isspace()):
                    pos += 1
                    continue
                segments.append(line[seg_start:pos].strip())
                if m.group("inline_lbl"):
                    raw_op = m.group("inline_lbl")
                    if m.group("il_solid") is not None:
                        lbl = _clean_label(m.group("il_solid"))
                        style = "solid"
                        arrow_end = raw_op.rstrip().endswith(">")
                        arrow_start = False
                    elif m.group("il_dot") is not None:
                        lbl = _clean_label(m.group("il_dot"))
                        style = "dotted"
                        arrow_end = raw_op.rstrip().endswith(">")
                        arrow_start = False
                    else:
                        lbl = _clean_label(m.group("il_thick"))
                        style = "thick"
                        arrow_end = raw_op.rstrip().endswith(">")
                        arrow_start = False
                else:
                    op = m.group("op")
                    lbl = _clean_label(m.group("pipe_lbl") or "")
                    if "." in op:
                        style = "dotted"
                    elif "=" in op:
                        style = "thick"
                    else:
                        style = "solid"
                    arrow_start = op.startswith("<")
                    arrow_end = op.endswith(">")
                edges.append({
                    "label": lbl,
                    "style": style,
                    "arrow_start": arrow_start,
                    "arrow_end": arrow_end,
                })
                pos = m.end()
                seg_start = pos
                continue
        pos += 1

    tail = line[seg_start:].strip()
    if tail:
        segments.append(tail)
    return segments, edges


def _parse_node_group(group_text, nodes, active_subgraphs, subgraph_map):
    """Parse 'A[One] & B(Two)' into list of node IDs, registering/upgrading nodes."""
    parts = []
    cur = []
    b_depth = 0
    in_quote = None
    for ch in group_text:
        if in_quote:
            cur.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ('"', "'"):
            in_quote = ch
            cur.append(ch)
            continue
        if ch in "([{":
            b_depth += 1
        elif ch in ")]}":
            b_depth = max(0, b_depth - 1)
        if ch == "&" and b_depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())

    ids = []
    for part in parts:
        parsed = _parse_node_token(part)
        if not parsed:
            continue
        nid, lbl, shape, _rest = parsed
        if nid not in nodes:
            nodes[nid] = {
                "id": nid,
                "label": lbl if lbl is not None else nid,
                "shape": shape if shape is not None else "rect",
            }
        else:
            if lbl is not None:
                nodes[nid]["label"] = lbl
            if shape is not None:
                nodes[nid]["shape"] = shape
        for sg_id in active_subgraphs:
            if nid not in subgraph_map[sg_id]["nodes"]:
                subgraph_map[sg_id]["nodes"].append(nid)
        ids.append(nid)
    return ids


def parse_mermaid_flowchart(source):
    """Parse Mermaid flowchart/graph source into structured dict, or None if unsupported/empty."""
    if not source or not source.strip():
        return None

    lines = []
    for raw in source.splitlines():
        no_comment = raw.split("%%", 1)[0].strip()
        if no_comment:
            lines.append(no_comment)
    if not lines:
        return None

    first_low = lines[0].lower()
    if any(first_low.startswith(d) for d in _UNSUPPORTED_DIAGRAMS):
        return None

    direction = "TD"
    start_idx = 0
    hm = _HEADER_RE.match(lines[0])
    if hm:
        direction = hm.group(1).upper()
        if direction == "TB":
            direction = "TD"
        start_idx = 1
    else:
        # Only parse headerless snippets if they clearly contain flowchart edges
        if not any("-->" in ln or "-.->" in ln or "==>" in ln for ln in lines):
            return None

    nodes = {}
    edges = []
    subgraphs = []
    subgraph_map = {}
    active_subgraphs = []
    sg_counter = 0

    for line in lines[start_idx:]:
        low = line.lower()
        if any(low.startswith(pfx) for pfx in _IGNORED_PREFIXES):
            continue
        if low == "end":
            if active_subgraphs:
                active_subgraphs.pop()
            continue
        sgm = _SUBGRAPH_RE.match(line)
        if sgm:
            sg_counter += 1
            if sgm.group(1):
                sg_id = sgm.group(1)
                sg_title = _clean_label(sgm.group(2))
            elif sgm.group(3) is not None:
                sg_id = f"_sg_{sg_counter}"
                sg_title = _clean_label(sgm.group(3))
            else:
                raw_t = _clean_label(sgm.group(4))
                sg_id = raw_t if re.match(r"^[A-Za-z0-9_.-]+$", raw_t) else f"_sg_{sg_counter}"
                sg_title = raw_t
            sg = {"id": sg_id, "title": sg_title, "nodes": []}
            subgraphs.append(sg)
            subgraph_map[sg_id] = sg
            active_subgraphs.append(sg_id)
            continue

        segments, line_edges = _split_top_level_edges(line)
        if not segments:
            continue
        group_ids = [
            _parse_node_group(seg, nodes, active_subgraphs, subgraph_map)
            for seg in segments
        ]
        for idx, edge_meta in enumerate(line_edges):
            if idx + 1 >= len(group_ids):
                break
            srcs = group_ids[idx]
            dsts = group_ids[idx + 1]
            for s_id in srcs:
                for d_id in dsts:
                    edges.append({
                        "src": s_id,
                        "dst": d_id,
                        "label": edge_meta["label"],
                        "style": edge_meta["style"],
                        "arrow_start": edge_meta["arrow_start"],
                        "arrow_end": edge_meta["arrow_end"],
                    })

    if not nodes:
        return None
    return {
        "direction": direction,
        "nodes": nodes,
        "edges": edges,
        "subgraphs": subgraphs,
    }


def _node_dimensions(node):
    lines = (node["label"] or node["id"]).splitlines() or [node["id"]]
    max_chars = max(len(ln) for ln in lines)
    n_lines = len(lines)
    shape = node.get("shape", "rect")
    text_w = max_chars * 7.6
    text_h = n_lines * 18.0
    if shape == "diamond":
        w = max(92.0, text_w + 56.0)
        h = max(64.0, text_h + 44.0)
        # Keep diamond visually balanced
        w = max(w, h * 1.25)
        h = max(h, w * 0.56)
    elif shape == "circle":
        diam = max(56.0, math.hypot(text_w + 18.0, text_h + 18.0))
        w = diam
        h = diam
    elif shape == "stadium":
        w = max(86.0, text_w + 42.0)
        h = max(40.0, text_h + 22.0)
    elif shape in ("subroutine", "cylinder"):
        w = max(92.0, text_w + 44.0)
        h = max(46.0, text_h + 26.0)
    else:
        w = max(84.0, text_w + 34.0)
        h = max(40.0, text_h + 22.0)
    return round(w, 1), round(h, 1), lines


def layout_flowchart(parsed):
    """Compute layered coordinates, node sizes, and subgraph bounds."""
    direction = parsed["direction"]
    is_horiz = direction in ("LR", "RL")
    is_rev = direction in ("BT", "RL")
    nodes = parsed["nodes"]
    edges = parsed["edges"]
    subgraphs = parsed["subgraphs"]
    node_order = list(nodes.keys())
    order_idx = {nid: idx for idx, nid in enumerate(node_order)}

    # Build adjacency ignoring self-loops for rank assignment
    out_adj = defaultdict(list)
    in_adj = defaultdict(list)
    for e in edges:
        s, d = e["src"], e["dst"]
        if s != d:
            out_adj[s].append(d)
            in_adj[d].append(s)

    # Identify DAG back-edges via iterative DFS coloring so cycles never hang
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {nid: WHITE for nid in node_order}
    back_edges = set()
    for start in node_order:
        if color[start] != WHITE:
            continue
        color[start] = GRAY
        stack = [(start, iter(out_adj[start]))]
        while stack:
            u, it = stack[-1]
            try:
                v = next(it)
                if color[v] == GRAY:
                    back_edges.add((u, v))
                elif color[v] == WHITE:
                    color[v] = GRAY
                    stack.append((v, iter(out_adj[v])))
            except StopIteration:
                color[u] = BLACK
                stack.pop()

    # Longest-path layering on DAG (excluding back-edges)
    dag_in = defaultdict(int)
    dag_out = defaultdict(list)
    for s in node_order:
        for d in out_adj[s]:
            if (s, d) in back_edges:
                continue
            dag_out[s].append(d)
            dag_in[d] += 1

    ranks = {nid: 0 for nid in node_order}
    q = deque(nid for nid in node_order if dag_in[nid] == 0)
    visited_cnt = 0
    while q:
        u = q.popleft()
        visited_cnt += 1
        for v in dag_out[u]:
            if ranks[v] < ranks[u] + 1:
                ranks[v] = ranks[u] + 1
            dag_in[v] -= 1
            if dag_in[v] == 0:
                q.append(v)
    if visited_cnt < len(node_order):
        # Safety fallback if any cycle slipped through
        max_r = max(ranks.values(), default=0)
        for nid in node_order:
            if dag_in[nid] > 0:
                ranks[nid] = min(ranks[nid], max_r)

    max_rank = max(ranks.values(), default=0)
    if is_rev:
        ranks = {nid: max_rank - r for nid, r in ranks.items()}

    layers = defaultdict(list)
    for nid in node_order:
        layers[ranks[nid]].append(nid)

    # One barycenter pass to reduce edge crossings
    for r in range(1, max_rank + 1):
        prev_pos = {nid: idx for idx, nid in enumerate(layers[r - 1])}
        def _bary(nid):
            preds = [prev_pos[p] for p in in_adj[nid] if p in prev_pos]
            if preds:
                return (sum(preds) / len(preds), order_idx[nid])
            return (float(order_idx[nid]), order_idx[nid])
        layers[r].sort(key=_bary)

    # Compute node sizes
    dims = {}
    for nid in node_order:
        dims[nid] = _node_dimensions(nodes[nid])

    layer_gap = 68.0 if is_horiz else 56.0
    cross_gap = 36.0 if is_horiz else 42.0
    pad_x = 34.0
    pad_y = 32.0

    # Measure primary & cross span of each layer
    layer_primary = {}
    layer_cross = {}
    max_cross = 0.0
    for r in range(max_rank + 1):
        l_nodes = layers[r]
        if not l_nodes:
            layer_primary[r] = 0.0
            layer_cross[r] = 0.0
            continue
        if is_horiz:
            layer_primary[r] = max(dims[n][0] for n in l_nodes)
            c_span = sum(dims[n][1] for n in l_nodes) + cross_gap * (len(l_nodes) - 1)
        else:
            layer_primary[r] = max(dims[n][1] for n in l_nodes)
            c_span = sum(dims[n][0] for n in l_nodes) + cross_gap * (len(l_nodes) - 1)
        layer_cross[r] = c_span
        max_cross = max(max_cross, c_span)

    # Extra room for subgraph headers if any
    has_subgraphs = bool(subgraphs)
    sg_extra = 22.0 if has_subgraphs else 0.0

    positions = {}
    cur_p = (pad_x if is_horiz else pad_y) + sg_extra
    for r in range(max_rank + 1):
        l_nodes = layers[r]
        c_span = layer_cross[r]
        start_c = (pad_y if is_horiz else pad_x) + (max_cross - c_span) / 2.0 + sg_extra
        cur_c = start_c
        for nid in l_nodes:
            w, h, lines = dims[nid]
            if is_horiz:
                cx = cur_p + layer_primary[r] / 2.0
                cy = cur_c + h / 2.0
                cur_c += h + cross_gap
            else:
                cx = cur_c + w / 2.0
                cy = cur_p + layer_primary[r] / 2.0
                cur_c += w + cross_gap
            positions[nid] = {
                "cx": cx,
                "cy": cy,
                "w": w,
                "h": h,
                "lines": lines,
                "rank": ranks[nid],
                "shape": nodes[nid]["shape"],
            }
        cur_p += layer_primary[r] + layer_gap

    # Subgraph bounding boxes
    sg_boxes = []
    for sg in subgraphs:
        sg_nodes = [positions[n] for n in sg["nodes"] if n in positions]
        if not sg_nodes:
            continue
        min_x = min(p["cx"] - p["w"] / 2.0 for p in sg_nodes) - 18.0
        max_x = max(p["cx"] + p["w"] / 2.0 for p in sg_nodes) + 18.0
        min_y = min(p["cy"] - p["h"] / 2.0 for p in sg_nodes) - 34.0
        max_y = max(p["cy"] + p["h"] / 2.0 for p in sg_nodes) + 18.0
        sg_boxes.append({
            "title": sg["title"],
            "x": min_x,
            "y": min_y,
            "w": max(100.0, max_x - min_x),
            "h": max(60.0, max_y - min_y),
        })

    # Normalize canvas bounds so nothing clips on negative coordinates or back-edge loops
    all_min_x = min(p["cx"] - p["w"] / 2.0 for p in positions.values())
    all_max_x = max(p["cx"] + p["w"] / 2.0 for p in positions.values())
    all_min_y = min(p["cy"] - p["h"] / 2.0 for p in positions.values())
    all_max_y = max(p["cy"] + p["h"] / 2.0 for p in positions.values())
    for box in sg_boxes:
        all_min_x = min(all_min_x, box["x"])
        all_max_x = max(all_max_x, box["x"] + box["w"])
        all_min_y = min(all_min_y, box["y"])
        all_max_y = max(all_max_y, box["y"] + box["h"])

    has_back = any(
        (e["src"], e["dst"]) in back_edges or e["src"] == e["dst"]
        for e in edges
    )
    loop_pad = 44.0 if has_back else 0.0
    shift_x = pad_x - all_min_x
    shift_y = pad_y - all_min_y
    for p in positions.values():
        p["cx"] += shift_x
        p["cy"] += shift_y
    for box in sg_boxes:
        box["x"] += shift_x
        box["y"] += shift_y

    total_w = round((all_max_x - all_min_x) + pad_x * 2.0 + (loop_pad if not is_horiz else 0.0), 1)
    total_h = round((all_max_y - all_min_y) + pad_y * 2.0 + (loop_pad if is_horiz else 0.0), 1)

    return {
        "direction": direction,
        "is_horiz": is_horiz,
        "width": max(160.0, total_w),
        "height": max(100.0, total_h),
        "positions": positions,
        "edges": edges,
        "back_edges": back_edges,
        "subgraphs": sg_boxes,
    }


def _arrowhead_polygon(tx, ty, dx, dy, color, size=8.5):
    mag = math.hypot(dx, dy)
    if mag < 1e-6:
        ux, uy = 0.0, 1.0
    else:
        ux, uy = dx / mag, dy / mag
    bx = tx - ux * size
    by = ty - uy * size
    px = -uy * (size * 0.55)
    py = ux * (size * 0.55)
    pts = f"{tx:.1f},{ty:.1f} {bx + px:.1f},{by + py:.1f} {bx - px:.1f},{by - py:.1f}"
    return f'<polygon points="{pts}" fill="{color}" />'


def _draw_node_shape(nid_pos, node_fill, node_stroke, accent):
    cx, cy, w, h = nid_pos["cx"], nid_pos["cy"], nid_pos["w"], nid_pos["h"]
    x, y = cx - w / 2.0, cy - h / 2.0
    shape = nid_pos["shape"]
    if shape == "diamond":
        pts = f"{cx:.1f},{y:.1f} {x + w:.1f},{cy:.1f} {cx:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
        return f'<polygon points="{pts}" fill="{node_fill}" stroke="{accent}" stroke-width="1.6" />'
    if shape == "circle":
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{w / 2.0:.1f}" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
    if shape == "stadium":
        r = h / 2.0
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" ry="{r:.1f}" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
    if shape == "rounded":
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" ry="10" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
    if shape == "subroutine":
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" ry="3" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
            f'<line x1="{x + 8:.1f}" y1="{y:.1f}" x2="{x + 8:.1f}" y2="{y + h:.1f}" stroke="{node_stroke}" stroke-width="1.3" />'
            f'<line x1="{x + w - 8:.1f}" y1="{y:.1f}" x2="{x + w - 8:.1f}" y2="{y + h:.1f}" stroke="{node_stroke}" stroke-width="1.3" />'
        )
    if shape == "cylinder":
        ry = 7.0
        return (
            f'<path d="M {x:.1f},{y + ry:.1f} L {x:.1f},{y + h - ry:.1f} '
            f'A {w / 2.0:.1f},{ry:.1f} 0 0 0 {x + w:.1f},{y + h - ry:.1f} '
            f'L {x + w:.1f},{y + ry:.1f} Z" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
            f'<ellipse cx="{cx:.1f}" cy="{y + ry:.1f}" rx="{w / 2.0:.1f}" ry="{ry:.1f}" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'
        )
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="5" ry="5" fill="{node_fill}" stroke="{node_stroke}" stroke-width="1.5" />'


def render_mermaid_flowchart_svg(source, theme=None, max_width=660):
    """Render a Mermaid flowchart/graph to a QtSvg-compatible themed SVG string."""
    parsed = parse_mermaid_flowchart(source)
    if parsed is None:
        return None
    layout = layout_flowchart(parsed)

    t = theme or {}
    bg_canvas = t.get("bg_editor", "#1e1e2e")
    node_fill = t.get("bg_panel", "#252538")
    fg = t.get("text", "#cdd6f4")
    accent = t.get("accent", "#89b4fa")
    border = t.get("border", "#45475a")
    muted = t.get("muted", "#9399b2")

    w = layout["width"]
    h = layout["height"]
    scale = min(1.0, float(max_width) / w) if max_width and w > max_width else 1.0
    disp_w = int(round(w * scale))
    disp_h = int(round(h * scale))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{disp_w}" height="{disp_h}" viewBox="0 0 {w:.1f} {h:.1f}">',
        f'<rect x="0.5" y="0.5" width="{w - 1:.1f}" height="{h - 1:.1f}" rx="8" ry="8" fill="{bg_canvas}" stroke="{border}" stroke-width="1" />',
    ]

    # 1. Subgraph containers
    for box in layout["subgraphs"]:
        parts.append(
            f'<rect x="{box["x"]:.1f}" y="{box["y"]:.1f}" width="{box["w"]:.1f}" height="{box["h"]:.1f}" '
            f'rx="7" ry="7" fill="{node_fill}" fill-opacity="0.35" stroke="{muted}" stroke-width="1.1" stroke-dasharray="5,4" />'
        )
        if box["title"]:
            parts.append(
                f'<text x="{box["x"] + 12:.1f}" y="{box["y"] + 18:.1f}" fill="{muted}" '
                f'font-family="sans-serif" font-size="11" font-weight="bold">{html.escape(box["title"])}</text>'
            )

    # 2. Edges & labels
    positions = layout["positions"]
    is_horiz = layout["is_horiz"]
    back_edges = layout["back_edges"]
    loop_idx = 0
    edge_labels = []

    for e in layout["edges"]:
        sp = positions.get(e["src"])
        dp = positions.get(e["dst"])
        if not sp or not dp:
            continue
        style = e["style"]
        stroke_w = "2.4" if style == "thick" else "1.5"
        dash_attr = ' stroke-dasharray="5,4"' if style == "dotted" else ""
        stroke_col = accent if style == "thick" else muted
        is_self = (e["src"] == e["dst"])
        is_back = (e["src"], e["dst"]) in back_edges

        if is_self:
            sx = sp["cx"] + sp["w"] / 2.0
            sy = sp["cy"] - 6.0
            tx = sp["cx"] + sp["w"] / 2.0
            ty = sp["cy"] + 6.0
            c1x, c1y = sx + 40.0, sy - 24.0
            c2x, c2y = tx + 40.0, ty + 24.0
            parts.append(
                f'<path d="M {sx:.1f},{sy:.1f} C {c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {tx:.1f},{ty:.1f}" '
                f'fill="none" stroke="{stroke_col}" stroke-width="{stroke_w}"{dash_attr} />'
            )
            if e["arrow_end"]:
                parts.append(_arrowhead_polygon(tx, ty, tx - c2x, ty - c2y, stroke_col))
            lx, ly = sx + 34.0, sp["cy"]
        elif is_back:
            loop_idx += 1
            offset = 28.0 + (loop_idx - 1) * 18.0
            if is_horiz:
                sx, sy = sp["cx"], sp["cy"] + sp["h"] / 2.0
                tx, ty = dp["cx"], dp["cy"] + dp["h"] / 2.0
                lane = max(sy, ty, h - 22.0) - 18.0 - (loop_idx - 1) * 6.0
                lane = min(h - 14.0, max(sy, ty) + offset)
                c1x, c1y = sx, lane
                c2x, c2y = tx, lane
                lx, ly = (sx + tx) / 2.0, lane - 4.0
            else:
                sx, sy = sp["cx"] + sp["w"] / 2.0, sp["cy"]
                tx, ty = dp["cx"] + dp["w"] / 2.0, dp["cy"]
                lane = min(w - 14.0, max(sx, tx) + offset)
                c1x, c1y = lane, sy
                c2x, c2y = lane, ty
                lx, ly = lane - 6.0, (sy + ty) / 2.0
            parts.append(
                f'<path d="M {sx:.1f},{sy:.1f} C {c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {tx:.1f},{ty:.1f}" '
                f'fill="none" stroke="{stroke_col}" stroke-width="{stroke_w}"{dash_attr} />'
            )
            if e["arrow_end"]:
                parts.append(_arrowhead_polygon(tx, ty, tx - c2x, ty - c2y, stroke_col))
            if e["arrow_start"]:
                parts.append(_arrowhead_polygon(sx, sy, sx - c1x, sy - c1y, stroke_col))
        else:
            if is_horiz:
                going_right = dp["cx"] >= sp["cx"]
                sx = sp["cx"] + (sp["w"] / 2.0 if going_right else -sp["w"] / 2.0)
                sy = sp["cy"]
                tx = dp["cx"] - (dp["w"] / 2.0 if going_right else -dp["w"] / 2.0)
                ty = dp["cy"]
                mid_x = (sx + tx) / 2.0
                c1x, c1y, c2x, c2y = mid_x, sy, mid_x, ty
            else:
                going_down = dp["cy"] >= sp["cy"]
                sx = sp["cx"]
                sy = sp["cy"] + (sp["h"] / 2.0 if going_down else -sp["h"] / 2.0)
                tx = dp["cx"]
                ty = dp["cy"] - (dp["h"] / 2.0 if going_down else -dp["h"] / 2.0)
                mid_y = (sy + ty) / 2.0
                c1x, c1y, c2x, c2y = sx, mid_y, tx, mid_y
            parts.append(
                f'<path d="M {sx:.1f},{sy:.1f} C {c1x:.1f},{c1y:.1f} {c2x:.1f},{c2y:.1f} {tx:.1f},{ty:.1f}" '
                f'fill="none" stroke="{stroke_col}" stroke-width="{stroke_w}"{dash_attr} />'
            )
            if e["arrow_end"]:
                parts.append(_arrowhead_polygon(tx, ty, tx - c2x, ty - c2y, stroke_col))
            if e["arrow_start"]:
                parts.append(_arrowhead_polygon(sx, sy, sx - c1x, sy - c1y, stroke_col))
            lx = 0.125 * sx + 0.375 * c1x + 0.375 * c2x + 0.125 * tx
            ly = 0.125 * sy + 0.375 * c1y + 0.375 * c2y + 0.125 * ty

        if e["label"]:
            edge_labels.append((lx, ly, e["label"]))

    # Edge label pills above lines
    for lx, ly, ltxt in edge_labels:
        first_line = ltxt.splitlines()[0]
        pw = max(24.0, len(first_line) * 6.8 + 12.0)
        ph = 18.0
        parts.append(
            f'<rect x="{lx - pw / 2.0:.1f}" y="{ly - ph / 2.0:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
            f'rx="4" ry="4" fill="{bg_canvas}" stroke="{border}" stroke-width="0.9" />'
        )
        parts.append(
            f'<text x="{lx:.1f}" y="{ly + 3.8:.1f}" text-anchor="middle" fill="{fg}" '
            f'font-family="sans-serif" font-size="11">{html.escape(first_line)}</text>'
        )

    # 3. Nodes & multiline text
    for nid, p in positions.items():
        parts.append(_draw_node_shape(p, node_fill, border, accent))
        n_lines = len(p["lines"])
        line_h = 16.0
        start_y = p["cy"] - ((n_lines - 1) * line_h) / 2.0 + 4.2
        if p["shape"] == "cylinder":
            start_y += 3.0
        for idx, ltxt in enumerate(p["lines"]):
            ly = start_y + idx * line_h
            parts.append(
                f'<text x="{p["cx"]:.1f}" y="{ly:.1f}" text-anchor="middle" fill="{fg}" '
                f'font-family="sans-serif" font-size="12">{html.escape(ltxt)}</text>'
            )

    parts.append("</svg>")
    return "".join(parts)


def render_mermaid_flowchart_html(source, theme=None, max_width=660):
    """Return QTextBrowser-ready HTML embedding a base64 SVG flowchart, or None."""
    svg = render_mermaid_flowchart_svg(source, theme=theme, max_width=max_width)
    if not svg:
        return None
    b64 = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    return (
        f"<div style='margin:12px 0; text-align:center;'>"
        f"<img src='data:image/svg+xml;base64,{b64}' alt='Flowchart' />"
        f"</div>"
    )
