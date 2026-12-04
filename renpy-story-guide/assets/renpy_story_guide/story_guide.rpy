# Companion guide runtime. Game-specific content is loaded from guide.json.

default persistent.renpy_story_guide_read = set()
default persistent.renpy_story_guide_paths = set()
default persistent.renpy_story_guide_cgs = set()
default persistent.renpy_story_guide_save_names = {}

init 10 python in renpy_story_guide:
    import builtins
    import json
    import renpy.exports as renpy
    from renpy import version_tuple
    import re
    from collections import namedtuple
    from collections import defaultdict

    def load_guide_data():
        try:
            with renpy.open_file("renpy_story_guide/guide.json", encoding="utf-8-sig") as source:
                data = json.load(source)
            if not isinstance(data, builtins.dict) or data.get("schema_version") != 1:
                raise ValueError("Unsupported guide data schema.")
            mode = data.get("gallery", {}).get("mode", "native")
            if mode not in ("native", "fallback"):
                raise ValueError("Invalid gallery mode.")
            if data.get("save_naming", {}).get("mode", "native") not in ("native", "local"):
                raise ValueError("Invalid save naming mode.")
            chinese_language = data.get("chinese_language", "chinese")
            if chinese_language is not None and (not isinstance(chinese_language, str) or not chinese_language):
                raise ValueError("Invalid Chinese language identifier.")
            points = data["nodes"]
            images = data.get("cgs", {})
            preferences = data.get("settings", {})
            ranges = {}
            for key, node in points.items():
                start, end = node["source"]["lines"]
                if type(start) is not int or type(end) is not int or not 1 <= start <= end or type(node["column"]) is not int:
                    raise ValueError("Invalid source range for {}.".format(key))
                ranges.setdefault(node["source"]["file"], []).append((start, end, key))
            connections = frozenset(tuple(edge) for edge in data["edges"])
            previews = frozenset(tuple(edge) for edge in data.get("preview_edges", ()))
            if not previews <= connections or any(points[left]["column"] >= points[right]["column"] for left, right in connections):
                raise ValueError("Each preview must be a forward edge in the story graph.")
            loops = frozenset(tuple(edge) for edge in data.get("loop_edges", ()))
            for left, right in loops:
                if (right, left) not in connections or not points[right].get("is_choice"):
                    raise ValueError("A loop must return an option to its choice.")
            for origin, scene, join in data.get("conditional_bypasses", ()):
                if not {(origin, scene), (origin, join), (scene, join)} <= connections:
                    raise ValueError("A conditional bypass needs both routes and their shared continuation.")
            claimed = set()
            for tag, style in data.get("route_styles", {}).items():
                swatch = style["color"]
                if not isinstance(swatch,str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",swatch):
                    raise ValueError("Invalid route colour for {}.".format(tag))
                styled = {tuple(pair) for pair in style["edges"]}
                triggers = {tuple(pair) for pair in style.get("select_on",())}
                if not styled or not styled <= connections | loops or claimed & styled or not triggers <= styled:
                    raise ValueError("Invalid or repeated route edge for {}.".format(tag))
                if "label" in style and (not isinstance(style["label"],builtins.list) or len(style["label"])!=2 or not all(isinstance(t,str) and t.strip() for t in style["label"])):
                    raise ValueError("Invalid route label for {}.".format(tag))
                if triggers and not isinstance(style.get("exclusive_group"),str):
                    raise ValueError("Missing exclusive group for {}.".format(tag))
                claimed.update(styled)
            for key, cg in images.items():
                if cg["node"] not in points or (mode == "fallback" and not cg.get("asset")):
                    raise ValueError("Invalid CG mapping for {}.".format(key))
            for entries in (points, images):
                for key, item in entries.items():
                    setting = item.get("setting")
                    if (setting is not None or item.get("requires_setting")) and setting not in preferences:
                        raise ValueError("Unknown setting for {}.".format(key))
                    for point, limit in item.get("start", {}).items():
                        if point not in points or (limit is not None and type(limit) is not int):
                            raise ValueError("Invalid save checkpoint for {}.".format(key))
            for target, checkpoint in data.get("route_notices", data.get("hidden_routes", {})).items():
                if (checkpoint not in points[target].get("start", {})
                        or points[checkpoint]["column"] >= points[target]["column"]):
                    raise ValueError("Invalid route notice checkpoint for {}.".format(target))
            return data, ranges, connections | loops, previews
        except (OSError, AttributeError, KeyError, TypeError, ValueError) as error:
            renpy.write_log("Companion guide could not load guide.json: " + str(error))
            return {}, {}, frozenset(), frozenset()

    guide_data, source_ranges, edges, preview_edges = load_guide_data()
    nodes = guide_data.get("nodes", {})
    cgs = guide_data.get("cgs", {})
    route_notices = guide_data.get("route_notices", guide_data.get("hidden_routes", {}))
    conditional_bypasses = tuple(guide_data.get("conditional_bypasses", ()))
    if "conditional_bypasses" not in guide_data:
        # Guides made before the explicit bypass field used hidden_routes and two preview edges.
        conditional_bypasses = tuple(
            (origin, scene, join)
            for origin, scene in preview_edges if scene in guide_data.get("hidden_routes", {})
            for point, join in edges if point == scene and (origin, join) in preview_edges
        )
    bypass_edges = frozenset((origin, join) for origin, scene, join in conditional_bypasses)
    bypass_scenes = frozenset(scene for origin, scene, join in conditional_bypasses)
    dialogue_complete = "end" if version_tuple[:2] <= (8, 2) else "interact_done"
    settings = guide_data.get("settings", {})
    entry_labels = frozenset(guide_data.get("entry_labels", ()))
    choice_nodes = frozenset(key for key, node in nodes.items() if node.get("is_choice"))
    line_ranges = {key: tuple(node["source"]["lines"]) for key, node in nodes.items()}
    start_points = {key: item["start"] for entries in (nodes, cgs) for key, item in entries.items() if item.get("start")}

    slot_pattern = re.compile(r"(\d+|auto|quick)-(\d+)\Z")
    metadata_key = "renpy_story_guide_v1"
    line_metadata_key = "renpy_story_guide_line_v1"
    route_metadata_key = "renpy_story_guide_route_v1"
    path_metadata_key = "renpy_story_guide_traversed_v1"
    save_name_limit = 32
    SaveRecord = namedtuple("SaveRecord", "slot kind point line time identity route name traversed", defaults=(frozenset(),))
    locked = "locked"
    view_width = 982
    view_height = 526
    node_width = 182
    node_height = 102

    def tr(zh, en):
        return zh if renpy.game.preferences.language == guide_data.get("chinese_language", "chinese") else en

    # Visual identity is independent of what this player is allowed to reveal.
    common_color = "#89939b"
    branch_palette = ("#63afe6", "#eda159", "#af86db", "#59b79e", "#e588b1", "#cfbc69")

    def build_route_styles():
        definitions = guide_data.get("route_styles", {})
        overrides = {tuple(pair): key for key, value in definitions.items() for pair in value["edges"]}
        colors = {key: value["color"] for key, value in definitions.items()}
        children, arrivals, styles = defaultdict(list), defaultdict(list), {}
        forward = [tuple(pair) for pair in guide_data.get("edges", ())]
        for a,b in forward:
            children[a].append(b)
        authored_colors = set(colors.values())
        def similar(color, other):
            return sum((int(color[i:i+2],16)-int(other[i:i+2],16))**2 for i in (1,3,5)) < 36**2
        ordinal = 0
        for a in sorted(nodes, key=lambda k:nodes[k]["column"]):
            inputs = arrivals[a]
            shared = tuple(tag for tag in inputs[0] if all(tag in path for path in inputs)) if inputs else ()
            # Reserve explicit colours first, so an automatic sibling never duplicates one.
            used = {colors[overrides[a,b]].lower() for b in children[a] if (a,b) in overrides}
            used.update(colors[tag].lower() for tag in shared)
            for b in children[a]:
                tag = overrides.get((a,b))
                if tag is None and len(children[a]) > 1:
                    tag = (a,b)
                    for _ in branch_palette:
                        color = branch_palette[ordinal % len(branch_palette)]
                        ordinal += 1
                        if not any(similar(color,c) for c in used | authored_colors):
                            break
                    else:
                        import colorsys
                        while True:
                            rgb = colorsys.hsv_to_rgb((ordinal * .61803398875) % 1, .52, .90)
                            ordinal += 1
                            color = "#%02x%02x%02x" % tuple(round(c*255) for c in rgb)
                            if color not in used:
                                break
                    used.add(color.lower())
                    colors[tag] = color
                path = shared + (tag,) if tag is not None and tag not in shared else shared
                arrivals[b].append(path)
                styles[a,b] = path
        for a,b in guide_data.get("loop_edges", ()):
            tag = overrides.get((a,b))
            styles[a,b] = (tag,) if tag is not None else styles.get((b,a),())
        return definitions, colors, styles

    route_definitions, route_colors, edge_styles = build_route_styles()

    def run_traversed(current):
        if renpy.store.main_menu:
            return frozenset()
        info = renpy.game.context(0).info
        route = getattr(info, "renpy_story_guide_run_route", ())
        result = getattr(info, "renpy_story_guide_traversed", frozenset()).union(zip(route, route[1:]))
        if route and (route[-1],current) in edges:
            result = result | {(route[-1],current)}
        return result

    def available_flow_edges(point, traversed):
        choices = defaultdict(set)
        for tag, spec in route_definitions.items():
            if spec.get("exclusive_group") and any(tuple(e) in traversed for e in spec.get("select_on", ())):
                choices[spec["exclusive_group"]].add(tag)
        allowed = set()
        for edge in edges:
            for tag in edge_styles.get(edge, ()):
                group = route_definitions.get(tag, {}).get("exclusive_group")
                selected = choices.get(group, ())
                if len(selected)==1 and tag not in selected:
                    break
            else:
                allowed.add(edge)
        if point not in nodes:
            return allowed
        outgoing = defaultdict(list)
        for a,b in allowed:
            outgoing[a].append(b)
        pending, visited = [point], {point}
        while pending:
            for b in outgoing[pending.pop()]:
                if b not in visited:
                    visited.add(b)
                    pending.append(b)
        return {edge for edge in allowed if edge[0] in visited}

    def flow_color(edge):
        tags = edge_styles.get(edge, ())
        return route_colors[tags[-1]] if tags else common_color

    def flow_order(paths, confirmed, available):
        return sorted(paths,key=lambda item: 2 if item[:2] in confirmed else 1 if item[:2] in available else 0)

    def visible_route_labels(key, paths):
        result = []
        for a,b,_ in paths:
            if key not in (a,b) or locked in (a,b):
                continue
            tags = edge_styles.get((a,b), ())
            if not tags:
                continue
            name = route_definitions.get(tags[-1], {}).get("label")
            label = tr(*name) if name else title(b)
            item = (flow_color((a,b)),label)
            if item not in result:
                result.append(item)
        return result

    def flow_geometry(positions,left,right):
        x1,y1 = positions[left]
        x2,y2 = positions[right]
        start=x1+node_width
        y1+=node_height//2
        y2+=node_height//2
        note=None
        if x1<x2:
            bend=min((start+x2)//2,start+20)
            level=y2
            bypass=(left,right) in bypass_edges
            crosses_card=any(x1<x<x2 and y<=y2<=y+node_height for x,y in positions.values())
            if (bypass and bypass_needs_lower_lane(positions,left,right)) or crosses_card:
                level=view_height-41 if bypass else 8
                points=[(start,y1),(bend,y1),(bend,level),(x2-12,level),(x2-12,y2),(x2,y2)]
            else:
                points=[(start,y1),(bend,y1),(bend,y2),(x2,y2)]
            if bypass:
                note=((start+x2)//2,level+9)
        else:
            near=x2-12
            far=start+9+6*((y1-71)//128%3)
            level=view_height-14-6*((y1-71)//128%3)
            points=[(start,y1),(far,y1),(far,level),(near,level),(near,y2),(x2,y2)]
        return [a+b for a,b in zip(points,points[1:]) if a!=b],note

    def flow_dash(color,weight,horizontal):
        period=(12,weight) if horizontal else (weight,12)
        ink=(7,weight) if horizontal else (weight,7)
        return renpy.store.Tile(renpy.store.Composite(period,(0,0),renpy.store.Solid(color,xysize=ink)))

    def chapter_text(key):
        return tr(*guide_data["chapter"][key])

    def has_fallback_gallery():
        return bool(cgs) and guide_data.get("gallery", {}).get("mode") == "fallback"

    def has_local_save_names():
        return guide_data.get("save_naming", {}).get("mode") == "local"

    def persistent_data():
        return renpy.store.persistent

    def merge_seen(old, new, combined):
        return builtins.set(old or ()) | builtins.set(new or ()) | builtins.set(combined or ())

    def source_location(context):
        # The starting point is the actual script context under a native game menu.
        node = renpy.game.script.namemap.get(context.current)
        if node is None:
            return None, 0
        filename = node.filename.replace("\\", "/")
        if "/tl/" in "/" + filename:
            identifier = context.translate_identifier or context.deferred_translate_identifier
            original = renpy.game.script.translator.default_translates.get(identifier)
            if original is None:
                return None, 0
            node = original
            filename = node.filename.replace("\\", "/")
        if filename.startswith("game/"):
            filename = filename[5:]
        if filename.endswith(".rpyc"):
            filename = filename[:-1]
        return filename, node.linenumber

    def progress_point():
        filename, line = source_location(renpy.game.context(0))
        key = next((key for start, end, key in source_ranges.get(filename, ()) if start <= line <= end), None)
        return key, line

    def position():
        return progress_point()[0]

    def in_story():
        return renpy.context_nesting_level() == 0 and not renpy.store.main_menu and not renpy.store._in_replay

    def append_route(route, key):
        if not route or (route[-1] != key and (route[-1], key) not in edges):
            return (key,)
        return route if route[-1] == key else route + (key,)

    def remember(point, previous):
        data = persistent_data()
        if point not in data.renpy_story_guide_read:
            data.renpy_story_guide_read = builtins.set(data.renpy_story_guide_read) | {point}
        path = (previous, point)
        if path in edges and path not in data.renpy_story_guide_paths:
            data.renpy_story_guide_paths = builtins.set(data.renpy_story_guide_paths) | {path}

    def record_read(key, inferred=False):
        context = renpy.game.context(0).info
        previous = getattr(context, "renpy_story_guide_last_read", None)
        # This also handles an old save made while the original choice screen was open.
        parent_choice = nodes[key].get("parent_choice")
        if parent_choice in choice_nodes and previous not in (key, parent_choice):
            record_read(parent_choice, inferred=True)
            previous = parent_choice
        remember(key, previous)
        context.renpy_story_guide_last_read = key
        if not inferred:
            route = getattr(context, "renpy_story_guide_run_route", ())
            confirmed = getattr(context, "renpy_story_guide_traversed", None)
            if confirmed is None:
                confirmed = frozenset(zip(route,route[1:]))
                context.renpy_story_guide_traversed = confirmed
            if route and (route[-1],key) in edges and (route[-1],key) not in confirmed:
                context.renpy_story_guide_traversed = confirmed | {(route[-1],key)}
            context.renpy_story_guide_run_route = append_route(route, key)

    def on_dialogue(event, interact=True, exception=False, last_segment=True, **kwargs):
        # Ren'Py 8.2 calls this event "end". Newer engines tested here provide "interact_done".
        if event != dialogue_complete or not interact or exception or not last_segment:
            return
        if not in_story() or renpy.config.skipping:
            return
        key = position()
        if key is None:
            return
        record_read(key)
        if has_fallback_gallery():
            for name, cg in cgs.items():
                if cg["node"] == key and renpy.showing(name):
                    persistent_data().renpy_story_guide_cgs.add(name)

    def on_choice():
        if not in_story() or renpy.current_interact_type() != "menu":
            return
        key = position()
        if key in choice_nodes:
            record_read(key)

    def on_label(label, abnormal):
        if label in entry_labels and in_story():
            context = renpy.game.context(0).info
            context.renpy_story_guide_last_read = None
            context.renpy_story_guide_run_route = ()
            context.renpy_story_guide_traversed = frozenset()

    def save_position(data):
        key, line = progress_point()
        if key is not None:
            data[metadata_key] = key
            data[line_metadata_key] = line
            info = renpy.game.context(0).info
            route = getattr(info, "renpy_story_guide_run_route", ())
            data[route_metadata_key] = list(append_route(route, key))
            data[path_metadata_key] = sorted(run_traversed(key))

    def can_show_entry():
        if (renpy.store._in_replay or renpy.store._windows_hidden or renpy.get_screen("confirm")
                or renpy.get_screen("renpy_story_guide_menu")):
            return False
        return not renpy.context()._menu or bool(renpy.get_screen("main_menu"))

    def title(key):
        if key == locked:
            return tr("未解锁剧情", "Undiscovered story")
        return tr(*nodes[key]["title"])

    def details(key):
        return tr(*nodes[key]["description"])

    def slot_name(slot, kind):
        page, index = slot.split("-")
        if kind == "quick":
            return tr("快速存档 · 槽位 " + index, "Quick save · Slot " + index)
        if kind == "auto":
            return tr("自动存档 · 槽位 " + index, "Autosave · Slot " + index)
        return tr("第 {} 页 · 槽位 {}".format(page, index), "Page {} · Slot {}".format(page, index))

    def save_identity(slot, info):
        timestamp = info.get("_ctime")
        if type(timestamp) in (int, float) and timestamp > 0:
            return ("created", timestamp)
        modified = renpy.slot_mtime(slot)
        return ("modified", modified) if modified is not None else None

    def local_save_name(slot, identity):
        if identity is None or not has_local_save_names():
            return ""
        entry = persistent_data().renpy_story_guide_save_names.get(slot)
        return entry[1] if entry and entry[0] == identity else ""

    def set_local_save_name(slot, identity, value):
        info = renpy.slot_json(slot)
        if not has_local_save_names() or identity is None or info is None or save_identity(slot, info) != identity:
            renpy.notify(tr("该存档已更新，请重新选择。", "This save has changed. Select it again."))
            return
        name = " ".join(value.split())[:save_name_limit]
        persistent = persistent_data()
        names = builtins.dict(persistent.renpy_story_guide_save_names)
        if name:
            names[slot] = (identity, name)
        else:
            names.pop(slot, None)
        persistent.renpy_story_guide_save_names = names
        renpy.save_persistent()

    def save_title(record, show_native=True):
        return local_save_name(record.slot, record.identity) or (record.name[:save_name_limit] if show_native else "") or slot_name(record.slot, record.kind)

    def literal_text(text):
        return text.replace("{", "{{")

    def recorded_route(route, point):
        if not isinstance(route, builtins.list) or not route or route[-1] != point:
            return ()
        if any(not isinstance(key, str) or key not in nodes for key in route):
            return ()
        return tuple(route) if all(pair in edges for pair in zip(route, route[1:])) else ()

    def save_records():
        saves = []
        for slot in renpy.list_slots():
            match = slot_pattern.fullmatch(slot)
            if not match:
                continue
            page = match.group(1)
            kind = page if page in ("auto", "quick") else "manual"
            info = renpy.slot_json(slot) or {}
            key = info.get(metadata_key)
            if not isinstance(key, str) or key not in nodes:
                key = None
            line = info.get(line_metadata_key)
            if key is None or type(line) is not int or not line_ranges[key][0] <= line <= line_ranges[key][1]:
                line = None
            identity = save_identity(slot, info)
            name = info.get("_save_name")
            route = recorded_route(info.get(route_metadata_key), key)
            raw = info.get(path_metadata_key)
            confirmed = frozenset(tuple(p) for p in raw if isinstance(p,(tuple,builtins.list)) and len(p)==2 and all(isinstance(k,str) for k in p) and tuple(p) in edges) if isinstance(raw,builtins.list) else frozenset()
            saves.append(SaveRecord(slot, kind, key, line, identity[1] if identity else 0, identity, route,
                                    name.strip() if isinstance(name, str) else "", confirmed.union(zip(route,route[1:]))))
        saves.sort(key=lambda row: row.time, reverse=True)
        return saves

    def save_slots(records, known, category):
        return [
            record if record.point in known else record._replace(point=None)
            for record in records
            if (record.point not in known if category == "unknown" else record.kind == category)
        ]

    def saved_highlight(records, selection, known):
        return next((record for record in records if (record.slot, record.identity) == selection
                     and record.point in known), None)

    def show_saved_route(record):
        set_var = renpy.store.SetScreenVariable
        return [set_var("highlight", (record.slot, record.identity)), set_var("selection", record.point),
                set_var("recenter", record.point), set_var("tab", "flow")]

    def trace_on_map(highlighted, known, paths):
        if highlighted is None:
            return set(), set(), paths
        trace = highlighted.route
        points = (set(trace) & known) | {highlighted.point}
        traversed = {edge for edge in highlighted.traversed if set(edge) <= known}
        points.update(k for edge in traversed for k in edge)
        missing = traversed - {path[:2] for path in paths}
        lines = paths + [(left, right, False) for left, right in sorted(missing)]
        return points, traversed, sorted(lines, key=lambda path: path[:2] in traversed)

    def eligible_line(target, point, line):
        allowed = start_points[target]
        if point not in allowed:
            return None
        limit = allowed[point]
        if line is not None:
            return line if limit is None or line <= limit else None
        start, end = line_ranges[point]
        # Older guide saves contain a node but no source line. Use it only if the whole node is early enough.
        return start if limit is None or end <= limit else None

    def recommended_save(target, records):
        candidates = []
        for record in records:
            route_line = eligible_line(target, record.point, record.line)
            if route_line is not None:
                candidates.append((nodes[record.point]["column"], route_line, record.kind == "manual", record.time, record.slot, record.kind))
        return max(candidates)[-2:] if candidates else None

    def can_continue(target):
        key, line = progress_point()
        return not renpy.store.main_menu and eligible_line(target, key, line) is not None

    def later_points(checkpoint):
        points = {checkpoint}
        ahead = {}
        for left, right in guide_data.get("edges", ()):
            ahead.setdefault(left, []).append(right)
        pending = [checkpoint]
        while pending:
            for point in ahead.get(pending.pop(), ()):
                if point not in points:
                    points.add(point)
                    pending.append(point)
        return points

    notice_points = {target: later_points(checkpoint) for target, checkpoint in route_notices.items()}

    def available_notices(known, current):
        return tuple(target for target, points in notice_points.items() if current in points or not points.isdisjoint(known))

    def theme(key, fallback):
        return getattr(getattr(renpy.store, "gui", None), key, fallback)

    def menu_background(in_main_menu):
        key = "main_menu_background" if in_main_menu else "game_menu_background"
        background = theme(key, None)
        if isinstance(background, str) and not (renpy.loadable(background) or renpy.has_image(background)):
            return None
        return background

    def art_allowed(cg):
        return not cg.get("requires_setting") or setting_enabled(settings[cg["setting"]])

    def art_entries(known):
        if not has_fallback_gallery():
            return {}
        data = persistent_data()
        return {
            name: (cg["node"], tr(*cg["title"]), cg["asset"])
            for name, cg in cgs.items()
            if cg["node"] in known and name in data.renpy_story_guide_cgs
            and art_allowed(cg)
        }

    def art_route(key):
        return tr(*cgs[key]["route"])

    def art_condition(key):
        return tr(*cgs[key]["condition"])

    def native_art_label(key):
        cg = cgs[key]
        if not has_fallback_gallery() and art_allowed(cg) and any(renpy.seen_image(image) for image in cg.get("image_names", (key,))):
            return tr(*cg["title"])
        return art_route(key)

    def native_gallery_screen():
        screen = guide_data.get("gallery", {}).get("entry_screen")
        return screen if screen and renpy.has_screen(screen) else None

    def cg_variants(key, images):
        if has_fallback_gallery():
            if key not in images:
                return [(False, None)]
            asset = images[key][2]
            return [(True, asset if renpy.loadable(asset) else None)]

        cg = cgs[key]
        variants = []
        for name in cg.get("image_names", ()):
            unlocked = art_allowed(cg) and renpy.seen_image(name)
            image = renpy.get_registered_image(name) if unlocked else None
            variants.append((unlocked, image))
        return variants or [(False, None)]

    def has_replay_supplement():
        return guide_data.get("gallery", {}).get("story_replay") == "fallback"

    def replay_action(entry):
        images = entry.get("seen_images")
        locked = None if images is None else not all(renpy.seen_image(image) for image in images)
        return renpy.store.Replay(entry["label"], locked=locked)

    def replay_actions(key):
        if not has_replay_supplement():
            return []
        return [(tr(*entry["title"]), replay_action(entry)) for entry in cgs[key].get("replays", ()) if renpy.has_label(entry["label"])]

    def setting_enabled(setting):
        return bool(getattr(renpy.game.preferences, setting["preference"], False))

    def setting_status(target):
        item = nodes.get(target) or cgs.get(target) or {}
        setting = settings.get(item.get("setting"))
        if setting is None:
            return None
        return tr(*setting["enabled" if setting_enabled(setting) else "disabled"])

    def map_art_start(key, visible):
        cg = cgs[key]
        point = cg["node"]
        if point in visible:
            return point
        return next((node for node in cg.get("map_checkpoints", ()) if node in visible), None)

    def view_state(records=()):
        data = persistent_data()
        read = set(nodes).intersection(data.renpy_story_guide_read)
        observed_paths = set(data.renpy_story_guide_paths)
        for record in records:
            if record.point in nodes:
                read.add(record.point)
                read.update(record.route)
                observed_paths.update(zip(record.route, record.route[1:]))
                observed_paths.update(record.traversed)
                read.update(k for edge in record.traversed for k in edge)
        current = None if renpy.store.main_menu else position()
        confirmed = run_traversed(current)
        observed_paths.update(confirmed)
        read.update(k for edge in confirmed for k in edge)
        last = getattr(renpy.game.context(0).info, "renpy_story_guide_last_read", None)
        if (last, current) in edges:
            observed_paths.add((last, current))
        reached = read | {current} if current is not None else read
        walked = {path for path in observed_paths if path in edges and set(path) <= reached}
        # Preview one decision and its immediate options, without walking later edges.
        next_choices = {right for left, right in preview_edges if left in reached and right in choice_nodes}
        preview_sources = reached | next_choices
        preview_paths = {path for path in preview_edges if path[0] in preview_sources}
        for origin, scene, join in conditional_bypasses:
            if origin in reached:
                preview_paths.update(((origin, scene), (origin, join), (scene, join)))
            elif scene in reached:
                preview_paths.add((scene, join))
        preview_paths -= walked
        visible = reached | {right for left, right in preview_paths}
        paths = [(left, right, False) for left, right in sorted(walked)]
        paths.extend((left, right, True) for left, right in sorted(preview_paths))
        # Place a single, anonymous tile. Its position never expands the hidden graph.
        frontier = {left for left, right in edges if left in reached and right not in visible}
        groups = {}
        for key in nodes:
            if key in visible:
                groups.setdefault(nodes[key]["column"], []).append(key)
        if frontier:
            parent = next((key for key in (current, last) if key in frontier), None)
            if parent is None:
                parent = max(frontier, key=lambda key: (nodes[key]["column"], key))
            groups.setdefault(nodes[parent]["column"] + 1, []).append(locked)
            paths.append((parent, locked, True))
        elif not visible:
            groups[0] = [locked]
        positions = {}
        # Leave room for a lower connector when a bypass crosses another card.
        layout_height = view_height - 50 if any((left, right) in bypass_edges for left, right, _ in paths) else view_height
        for column, group in enumerate(groups[rank] for rank in sorted(groups)):
            gap = min(128, (layout_height - node_height) // max(1, len(group) - 1))
            top = (layout_height - node_height - (len(group) - 1) * gap) // 2
            if len(group) == 1 and group[0] in bypass_scenes:
                top = max(34, top - 128)
            for row, key in enumerate(group):
                positions[key] = (26 + column * 222, top + row * gap)
        width = max(view_width, max(x for x, y in positions.values()) + node_width + 28)
        return read, current, positions, paths, width

    def default_selection(known, current):
        if current is not None:
            return current
        return next((key for key in reversed(nodes) if key in known), None)

    def focus_offset(positions, key, anchor=.6):
        if key not in positions:
            return 0
        x, _ = positions[key]
        return max(0, x + node_width // 2 - int(view_width * anchor))

    def center_on(adjustment, positions, key):
        if key in positions:
            adjustment.change(focus_offset(positions, key))

    def bypass_needs_lower_lane(positions, left, right):
        x1, y1 = positions[left]
        x2, y2 = positions[right]
        line = y1 + node_height // 2
        return y1 != y2 or any(x1 < x < x2 and y <= line < y + node_height for x, y in positions.values())

    if guide_data:
        for field in ("renpy_story_guide_read", "renpy_story_guide_paths", "renpy_story_guide_cgs"):
            renpy.register_persistent(field, merge_seen)

        renpy.config.all_character_callbacks.append(on_dialogue)
        renpy.config.start_interact_callbacks.append(on_choice)
        renpy.config.label_callbacks.append(on_label)
        renpy.config.save_json_callbacks.append(save_position)
        renpy.config.always_shown_screens.append("renpy_story_guide_entry")


screen renpy_story_guide_entry():
    zorder 95
    if renpy_story_guide.guide_data and renpy_story_guide.can_show_entry():
        textbutton renpy_story_guide.tr("攻略", "Guide"):
            id "renpy_story_guide_open"
            style "renpy_story_guide_button"
            xalign 1.0
            yalign 0.0
            xoffset -28
            yoffset 24
            action ShowMenu("renpy_story_guide_menu", _transition=None)
        key "K_g" action ShowMenu("renpy_story_guide_menu", _transition=None)

    elif renpy_story_guide.has_replay_supplement() and not _in_replay:
        $ native_gallery = renpy_story_guide.native_gallery_screen()
        if native_gallery and renpy.get_screen(native_gallery):
            textbutton renpy_story_guide.tr("CG 走法与回放", "CG routes and replay"):
                id "renpy_story_guide_gallery_shortcut"
                style "renpy_story_guide_button"
                xalign 1.0
                yalign 0.0
                xoffset -28
                yoffset 24
                action ShowMenu("renpy_story_guide_menu", "gallery", _transition=None)


transform renpy_story_guide_fit:
    zoom min(config.screen_width / 1920.0, config.screen_height / 1080.0)


screen renpy_story_guide_menu(initial_tab=None):
    tag menu
    modal True

    $ has_walk = bool(renpy_story_guide.guide_data.get("walkthrough", {}).get("sections")) and renpy.has_screen("renpy_story_guide_walkthrough")
    default tab = initial_tab or ("walk" if has_walk else "flow")
    default rpg_selection = None
    default rpg_chapters = False
    default rpg_focus = None
    default rpg_scroll = ui.adjustment(value=renpy_story_guide.rpg_offset(renpy_story_guide.rpg_location()[0]) if has_walk else 0)
    default notice_selection = None
    default category = "manual"
    default selection = None
    default art = None
    default art_variant = None
    default cg_detail_scroll = ui.adjustment()
    default recenter = None
    default highlight = None
    default rename_target = None
    default rename_value = ""

    $ records = renpy_story_guide.save_records()
    $ known, current, positions, paths, width = renpy_story_guide.view_state(records)
    $ scroll_limit = width - renpy_story_guide.view_width
    default scroll = ui.adjustment(range=scroll_limit, value=min(scroll_limit, renpy_story_guide.focus_offset(positions, current, anchor=.4)))
    $ visible = set(positions) - {renpy_story_guide.locked}
    $ available_routes = renpy_story_guide.available_notices(known, current)
    $ selected = selection if selection in visible else renpy_story_guide.default_selection(known, current)
    $ slots = renpy_story_guide.save_slots(records, known, category)
    $ highlighted = renpy_story_guide.saved_highlight(records, highlight, known)
    $ images = renpy_story_guide.art_entries(known)
    $ headings = { "flow": renpy_story_guide.tr("剧情流程图", "Story map"), "saves": renpy_story_guide.tr("存档", "Saves"), "gallery": renpy_story_guide.tr("CG 走法", "CG routes"), "notices": renpy_story_guide.tr("路线条件", "Route conditions") }
    $ tabs = ("flow", "saves", "gallery") if renpy_story_guide.cgs else ("flow", "saves")
    if has_walk:
        $ headings["walk"] = renpy_story_guide.tr("主线手记","Walkthrough")
        $ tabs = ("walk",) + tabs
    $ active_tab = tab if tab in tabs or (tab == "notices" and available_routes) else "flow"

    $ background = renpy_story_guide.menu_background(main_menu)
    if background is not None:
        add background
    if renpy.loadable("gui/overlay/game_menu.png"):
        add "gui/overlay/game_menu.png"
    else:
        add Solid("#0f0b14db")

    fixed:
        xysize (1920, 1080)
        align (.5, .5)
        at renpy_story_guide_fit

        text renpy_story_guide.tr("攻略", "Guide"):
            style "renpy_story_guide_heading"
            color renpy_story_guide.theme("hover_color", "#c184ff")
            size 66
            xpos 64
            ypos 53

        vbox:
            xpos 67
            yalign .49
            spacing 23
            for key in tabs:
                textbutton headings[key]:
                    id "renpy_story_guide_tab_" + key
                    style "renpy_story_guide_nav"
                    selected active_tab == key
                    action SetScreenVariable("tab", key)

            button:
                id "renpy_story_guide_return"
                style "renpy_story_guide_button"
                action Return()
                text renpy_story_guide.tr("返回", "Return"):
                    style "renpy_story_guide_button_text"
                    substitute False

        text headings[active_tab]:
            style "renpy_story_guide_heading"
            xpos 477
            ypos 66

        if rename_target is not None:
            key "game_menu" action SetScreenVariable("rename_target", None)
        elif active_tab == "notices":
            key "game_menu" action SetScreenVariable("tab", "flow")
        else:
            key "game_menu" action Return()

        if active_tab == "walk":
            use expression "renpy_story_guide_walkthrough" pass (rpg_selection, rpg_chapters, rpg_scroll, rpg_focus)
        elif active_tab == "flow":
            use renpy_story_guide_flow(known, current, positions, paths, width, selected, slots, images, records, scroll, highlighted, available_routes, cg_detail_scroll)
            if recenter is not None:
                timer .08 action [ Function(renpy_story_guide.center_on, scroll, positions, recenter), SetScreenVariable("recenter", None) ]
        elif active_tab == "saves":
            use renpy_story_guide_saves(slots, category)
        elif active_tab == "notices":
            $ route = notice_selection if notice_selection in available_routes else available_routes[0]
            use renpy_story_guide_route_notices(available_routes, route, records, visible)
        elif active_tab == "gallery":
            $ selected_cg = art if art in renpy_story_guide.cgs else next(iter(renpy_story_guide.cgs))
            use renpy_story_guide_cg_routes(selected_cg, art_variant, images, records, visible, cg_detail_scroll)

        if rename_target is not None:
            use renpy_story_guide_rename(rename_target, rename_value)


screen renpy_story_guide_flow(known, current, positions, paths, width, selected, slots, images, records, scroll, highlighted, available_routes, cg_detail_scroll):
    $ trace_nodes, trace_edges, draw_paths = renpy_story_guide.trace_on_map(highlighted, known, paths)
    $ confirmed = trace_edges if highlighted is not None else renpy_story_guide.run_traversed(current)
    $ available = renpy_story_guide.available_flow_edges(highlighted.point if highlighted is not None else current,confirmed)
    $ draw_paths = renpy_story_guide.flow_order(draw_paths,confirmed,available)
    hbox:
        xpos 477
        ypos 166
        spacing 16

        frame:
            style "renpy_story_guide_panel"
            xsize 1014

            vbox:
                spacing 15
                fixed:
                    xsize renpy_story_guide.view_width
                    ysize 51
                    text (renpy_story_guide.chapter_text("title") if known else renpy_story_guide.tr("剧情进度", "Story progress")):
                        style "renpy_story_guide_subheading"
                        yalign .5
                    hbox:
                        xalign 1.0
                        yalign .5
                        spacing 10
                        if available_routes:
                            textbutton renpy_story_guide.tr("路线条件", "Route conditions"):
                                id "renpy_story_guide_open_route_notices"
                                style "renpy_story_guide_button"
                                action SetScreenVariable("tab", "notices")
                        if current in positions:
                            textbutton renpy_story_guide.tr("定位当前", "Locate current"):
                                id "renpy_story_guide_locate_current"
                                style "renpy_story_guide_button"
                                action [ SetScreenVariable("selection", current), SetScreenVariable("recenter", current) ]

                viewport:
                    id "renpy_story_guide_map"
                    xsize renpy_story_guide.view_width
                    ysize renpy_story_guide.view_height
                    mousewheel "horizontal"
                    draggable True
                    xadjustment scroll
                    scrollbars ("horizontal" if width > renpy_story_guide.view_width else None)

                    fixed:
                        xsize width
                        ysize renpy_story_guide.view_height
                        add Solid("#120e18")

                        for left, right, preview in draw_paths:
                            $ pair = (left,right)
                            $ solid = pair in confirmed
                            $ dim = not solid and right != renpy_story_guide.locked and pair not in available
                            $ color = renpy_story_guide.flow_color(pair) + ("65" if dim else "")
                            $ weight = 4 if solid else 2
                            $ segments, bypass_note = renpy_story_guide.flow_geometry(positions,left,right)
                            for sx,sy,ex,ey in segments:
                                fixed:
                                    id ("renpy_story_guide_trace_"+left+"_"+right if pair in trace_edges and (sx,sy)==segments[0][:2] else None)
                                    pos (min(sx,ex),min(sy,ey))
                                    xysize (abs(ex-sx)+weight,abs(ey-sy)+weight)
                                    if solid:
                                        add Solid(color)
                                    else:
                                        add renpy_story_guide.flow_dash(color,weight,sy==ey)
                            if bypass_note is not None:
                                text renpy_story_guide.tr("未满足条件", "Conditions unmet"):
                                    id "renpy_story_guide_bypass_" + left + "_" + right
                                    style "renpy_story_guide_small"
                                    pos bypass_note
                                    xanchor .5

                        for key, (x, y) in positions.items():
                            if key == renpy_story_guide.locked:
                                frame:
                                    id "renpy_story_guide_locked"
                                    style "renpy_story_guide_locked"
                                    pos (x, y)
                                    xysize (renpy_story_guide.node_width, renpy_story_guide.node_height)
                                    text renpy_story_guide.title(key):
                                        style "renpy_story_guide_text"
                                        align (.5, .5)
                                        color "#b7aebe"
                            else:
                                $ node_saves = sum(1 for record in slots if record.point == key)
                                $ node_images = sum(1 for entry in renpy_story_guide.cgs.values() if entry["node"] == key)
                                if key == current:
                                    text renpy_story_guide.tr("你在这里", "You are here"):
                                        id "renpy_story_guide_current"
                                        style "renpy_story_guide_small"
                                        color "#e5baff"
                                        pos (x, max(0, y - 34))
                                button:
                                    id "renpy_story_guide_node_" + key
                                    style ("renpy_story_guide_traced_node" if key in trace_nodes else ("renpy_story_guide_node" if key in known else "renpy_story_guide_preview_node"))
                                    pos (x, y)
                                    xysize (renpy_story_guide.node_width, renpy_story_guide.node_height)
                                    selected key == selected
                                    action SetScreenVariable("selection", key)
                                    vbox:
                                        spacing 7
                                        yalign .5
                                        text renpy_story_guide.title(key) style "renpy_story_guide_node_text"
                                        $ is_preview = key not in known and key != current
                                        if is_preview or node_saves or node_images:
                                            $ save_badge = renpy_story_guide.tr("{} 存档", "{} save" if node_saves == 1 else "{} saves").format(node_saves)
                                            $ badges = ([renpy_story_guide.tr("查看条件", "Conditions")] if is_preview else []) + ([save_badge] if node_saves else []) + ([str(node_images) + " CG"] if node_images else [])
                                            text " · ".join(badges) style "renpy_story_guide_badge"

                if highlighted is not None:
                    hbox:
                        spacing 12
                        text renpy_story_guide.literal_text(renpy_story_guide.save_title(highlighted)):
                            id "renpy_story_guide_route_highlight"
                            style "renpy_story_guide_small"
                            substitute False
                            color "#f2c279"
                            xmaximum 560
                            yalign .5
                        textbutton renpy_story_guide.tr("读取存档", "Load save"):
                            id "renpy_story_guide_load_highlighted"
                            style "renpy_story_guide_button"
                            action FileLoad(highlighted.slot, slot=True)
                        textbutton renpy_story_guide.tr("清除高亮", "Clear highlight"):
                            id "renpy_story_guide_clear_highlight"
                            style "renpy_story_guide_button"
                            action SetScreenVariable("highlight", None)
                    if not trace_edges:
                        text renpy_story_guide.tr("此档仅能高亮存档节点。", "Only the saved node can be highlighted for this save.") style "renpy_story_guide_small"
                else:
                    text renpy_story_guide.tr("灰色 公共段　·　彩色 分支　·　实线 本档走过　·　虚线 未走　·　淡色 当前不可达", "Grey: shared · Colour: branch · Solid: travelled · Dashed: untravelled · Faded: unavailable") style "renpy_story_guide_small"

        frame:
            style "renpy_story_guide_panel"
            xsize 380
            ysize 685

            if selected is not None:
                $ related_art = [key for key, entry in renpy_story_guide.cgs.items() if entry["node"] == selected]
                $ related_saves = [record for record in slots if record.point == selected]
                $ status = renpy_story_guide.tr("当前位置", "Current position") if selected == current else (renpy_story_guide.tr("已阅读", "Read") if selected in known else renpy_story_guide.tr("未阅读 · 可查看条件", "Unread · Conditions available"))
                $ has_conditions = selected in renpy_story_guide.start_points
                viewport:
                    mousewheel True
                    draggable True
                    vbox:
                        spacing 12
                        text status style "renpy_story_guide_small" color renpy_story_guide.theme("hover_color", "#c184ff")
                        text renpy_story_guide.title(selected) style "renpy_story_guide_subheading"
                        for swatch, route_label in renpy_story_guide.visible_route_labels(selected, paths):
                            text ("━ "+route_label) color swatch style "renpy_story_guide_small" substitute False
                        if has_conditions:
                            text renpy_story_guide.tr("进入条件", "Entry conditions") style "renpy_story_guide_small" color renpy_story_guide.theme("hover_color", "#c184ff")
                        text renpy_story_guide.details(selected) style "renpy_story_guide_text"
                        if has_conditions:
                            $ setting = renpy_story_guide.setting_status(selected)
                            if setting is not None:
                                text setting style "renpy_story_guide_small"
                            use renpy_story_guide_start(selected, records)
                        if related_art:
                            text renpy_story_guide.tr("此路线的 CG", "CGs on this route") style "renpy_story_guide_subheading"
                            for key in related_art:
                                $ cg_label = images[key][1] if key in images else renpy_story_guide.art_route(key)
                                textbutton cg_label:
                                    id "renpy_story_guide_flow_cg_" + key
                                    style "renpy_story_guide_button"
                                    action [ SetScreenVariable("art", key), SetScreenVariable("art_variant", None), SetScreenVariable("tab", "gallery"), Function(cg_detail_scroll.change, 0) ]
                        if related_saves or not has_conditions:
                            text renpy_story_guide.tr("此处的存档", "Saves at this point") style "renpy_story_guide_subheading"
                            if related_saves:
                                for record in related_saves:
                                    button:
                                        id "renpy_story_guide_flow_highlight_" + record.slot
                                        style "renpy_story_guide_button"
                                        action renpy_story_guide.show_saved_route(record)
                                        text renpy_story_guide.literal_text(renpy_story_guide.save_title(record)):
                                            style "renpy_story_guide_button_text"
                                            substitute False
                            else:
                                text renpy_story_guide.tr("此处没有这类存档。", "There are no saves of this type here.") style "renpy_story_guide_small"
            else:
                vbox:
                    spacing 15
                    text renpy_story_guide.tr("剧情尚未解锁", "Story not yet discovered") style "renpy_story_guide_subheading"
                    text renpy_story_guide.tr("继续阅读游戏剧情，读过的节点会出现在流程图里。", "Continue playing to reveal the story you have read.") style "renpy_story_guide_text"


screen renpy_story_guide_route_notices(available_routes, route, records, visible):
    $ checkpoint = renpy_story_guide.route_notices[route]
    $ map_point = route if route in visible else checkpoint if checkpoint in visible else None
    hbox:
        pos (477, 166)
        spacing 16
        frame:
            style "renpy_story_guide_panel"
            xsize 330
            vbox:
                spacing 12
                for key in available_routes:
                    textbutton renpy_story_guide.title(key):
                        id "renpy_story_guide_route_notice_" + key
                        style "renpy_story_guide_button"
                        selected key == route
                        action SetScreenVariable("notice_selection", key)
        frame:
            style "renpy_story_guide_panel"
            xysize (1048, 685)
            viewport:
                mousewheel True
                draggable True
                vbox:
                    xfill True
                    spacing 18
                    text renpy_story_guide.title(route) style "renpy_story_guide_subheading"
                    text renpy_story_guide.details(route):
                        id "renpy_story_guide_route_condition"
                        style "renpy_story_guide_text"
                        substitute False
                    use renpy_story_guide_start(route, records)
                    if map_point is not None:
                        textbutton (renpy_story_guide.tr("在图上查看", "Show on map") if map_point == route else renpy_story_guide.tr("在图上查看起点", "Show starting choice on map")):
                            id "renpy_story_guide_route_on_map"
                            style "renpy_story_guide_button"
                            action [ SetScreenVariable("selection", map_point), SetScreenVariable("recenter", map_point), SetScreenVariable("tab", "flow") ]


screen renpy_story_guide_start(target, records):
    $ checkpoint = renpy_story_guide.recommended_save(target, records)
    $ current_is_eligible = renpy_story_guide.can_continue(target)
    vbox:
        spacing 7
        text renpy_story_guide.tr("从哪里开始", "Where to start") style "renpy_story_guide_small" color renpy_story_guide.theme("hover_color", "#c184ff")
        if checkpoint is not None:
            text renpy_story_guide.slot_name(*checkpoint) style "renpy_story_guide_small"
            textbutton renpy_story_guide.tr("读取推荐存档", "Load recommended save"):
                id "renpy_story_guide_recommended_load"
                style "renpy_story_guide_button"
                action FileLoad(checkpoint[0], slot=True)
        if current_is_eligible:
            textbutton renpy_story_guide.tr("返回当前剧情", "Continue current story"):
                style "renpy_story_guide_button"
                action Return()
        elif checkpoint is None:
            text renpy_story_guide.chapter_text("no_suitable_save") style "renpy_story_guide_small"


screen renpy_story_guide_saves(slots, category):
    $ categories = (("manual", renpy_story_guide.tr("手动", "Manual")), ("quick", renpy_story_guide.tr("快速", "Quick")), ("auto", renpy_story_guide.tr("自动", "Auto")), ("unknown", renpy_story_guide.tr("未定位", "Unmapped")))
    vbox:
        xpos 477
        ypos 166
        xsize 1410
        spacing 18
        hbox:
            spacing 12
            for kind, name in categories:
                textbutton name:
                    id "renpy_story_guide_saves_" + kind
                    style "renpy_story_guide_button"
                    selected category == kind
                    action SetScreenVariable("category", kind)
        if slots:
            vpgrid:
                cols 3
                spacing 17
                xsize 1400
                ysize 698
                mousewheel True
                draggable True
                scrollbars ("vertical" if len(slots) > 3 else None)
                for record in slots:
                    $ slot, point = record.slot, record.point
                    $ default_name = renpy_story_guide.slot_name(slot, record.kind)
                    $ display_name = renpy_story_guide.save_title(record, show_native=point is not None)
                    frame:
                        style "renpy_story_guide_panel"
                        xsize 440
                        ysize 418
                        vbox:
                            spacing 6
                            button:
                                id "renpy_story_guide_highlight_" + slot
                                xysize (404, 176)
                                padding (0, 0)
                                action (renpy_story_guide.show_saved_route(record) if point is not None else NullAction())
                                if point is not None:
                                    add Transform(FileScreenshot(slot, slot=True), xysize=(404, 176), fit="contain") align (.5, .5)
                                else:
                                    add Solid("#17121d")
                                    text renpy_story_guide.tr("未定位", "Unmapped") style "renpy_story_guide_text" align (.5, .5)
                            text renpy_story_guide.literal_text(display_name):
                                style "renpy_story_guide_text"
                                substitute False
                            if display_name != default_name:
                                text default_name style "renpy_story_guide_small"
                            if point is not None:
                                text renpy_story_guide.title(point):
                                    id "renpy_story_guide_save_location_" + slot
                                    style "renpy_story_guide_small"
                                    color renpy_story_guide.theme("hover_color", "#c184ff")
                            text FileTime(slot, slot=True, format="%Y-%m-%d %H:%M") style "renpy_story_guide_small"
                            hbox:
                                spacing 7
                                textbutton renpy_story_guide.tr("读取存档", "Load save"):
                                    id "renpy_story_guide_load_button_" + slot
                                    style "renpy_story_guide_button"
                                    action FileLoad(slot, slot=True)
                                if point is not None:
                                    textbutton (renpy_story_guide.tr("高亮路线", "Highlight route") if record.traversed else renpy_story_guide.tr("定位节点", "Locate node")):
                                        id "renpy_story_guide_save_on_map_" + slot
                                        style "renpy_story_guide_button"
                                        action renpy_story_guide.show_saved_route(record)
                                if renpy_story_guide.has_local_save_names() and record.identity is not None:
                                    textbutton renpy_story_guide.tr("命名", "Name"):
                                        id "renpy_story_guide_rename_" + slot
                                        style "renpy_story_guide_button"
                                        action [ SetScreenVariable("rename_value", renpy_story_guide.local_save_name(slot, record.identity)), SetScreenVariable("rename_target", (slot, record.identity)) ]
        else:
            text renpy_story_guide.tr("这里还没有这类存档。", "There are no saves of this type yet.") style "renpy_story_guide_text"


screen renpy_story_guide_rename(target, value):
    $ save_name = [ Function(renpy_story_guide.set_local_save_name, target[0], target[1], value), SetScreenVariable("rename_target", None) ]
    button:
        xfill True
        yfill True
        background Solid("#08060bee")
        action SetScreenVariable("rename_target", None)
    frame:
        style "renpy_story_guide_panel"
        xsize 760
        align (.5, .5)
        vbox:
            spacing 17
            text renpy_story_guide.tr("命名存档", "Name save") style "renpy_story_guide_subheading"
            frame:
                style "renpy_story_guide_panel"
                xfill True
                background Solid("#282031")
                input:
                    id "renpy_story_guide_name_input"
                    style "renpy_story_guide_text"
                    value ScreenVariableInputValue("rename_value")
                    length renpy_story_guide.save_name_limit
            text renpy_story_guide.tr("留空并保存可恢复槽位名。", "Save an empty name to restore the slot label.") style "renpy_story_guide_small"
            hbox:
                spacing 10
                textbutton renpy_story_guide.tr("保存名称", "Save name"):
                    id "renpy_story_guide_commit_name"
                    style "renpy_story_guide_button"
                    action save_name
                textbutton renpy_story_guide.tr("取消", "Cancel"):
                    style "renpy_story_guide_button"
                    action SetScreenVariable("rename_target", None)


screen renpy_story_guide_cg_routes(selected, variant, images, records, visible, detail_scroll):
    $ native_gallery = renpy_story_guide.native_gallery_screen()
    $ checkpoint = renpy_story_guide.map_art_start(selected, visible)
    $ setting = renpy_story_guide.setting_status(selected)
    $ replays = renpy_story_guide.replay_actions(selected)
    $ variants = renpy_story_guide.cg_variants(selected, images)
    $ first_visible = next((i for i, (_, image) in enumerate(variants) if image is not None), 0)
    $ variant_index = variant if variant is not None and 0 <= variant < len(variants) else first_visible
    $ unlocked, preview = variants[variant_index]
    hbox:
        pos (477, 166)
        spacing 16
        frame:
            style "renpy_story_guide_panel"
            xysize (410, 738)
            vbox:
                spacing 16
                if native_gallery:
                    textbutton renpy_story_guide.tr("打开画廊", "Open gallery"):
                        id "renpy_story_guide_open_native_gallery"
                        style "renpy_story_guide_button"
                        action ShowMenu(native_gallery)
                viewport:
                    mousewheel True
                    draggable True
                    scrollbars "vertical"
                    vscrollbar_xsize 7
                    vscrollbar_unscrollable "hide"
                    vbox:
                        xfill True
                        spacing 10
                        for key in renpy_story_guide.cgs:
                            button:
                                id "renpy_story_guide_route_" + key
                                xfill True
                                style "renpy_story_guide_button"
                                selected key == selected
                                action [ SetScreenVariable("art", key), SetScreenVariable("art_variant", None), Function(detail_scroll.change, 0) ]
                                text (images[key][1] if key in images else renpy_story_guide.native_art_label(key)):
                                    style "renpy_story_guide_button_text"
                                    substitute False
        frame:
            id "renpy_story_guide_cg_details"
            style "renpy_story_guide_panel"
            xysize (978, 738)
            viewport:
                mousewheel True
                draggable True
                scrollbars "vertical"
                vscrollbar_xsize 7
                vscrollbar_unscrollable "hide"
                yadjustment detail_scroll
                vbox:
                    xfill True
                    spacing 17
                    text (images[selected][1] if selected in images else renpy_story_guide.native_art_label(selected)):
                        style "renpy_story_guide_subheading"
                        substitute False
                    fixed:
                        xysize (896, 392)
                        add Solid("#100d15")
                        if preview is not None:
                            add Transform(preview, xysize=(896, 392), fit="contain"):
                                id "renpy_story_guide_cg_preview"
                                align (.5, .5)
                        else:
                            text (renpy_story_guide.tr("图片不可用", "Image unavailable") if unlocked else renpy_story_guide.tr("未解锁", "Locked")):
                                id ("renpy_story_guide_cg_unavailable" if unlocked else "renpy_story_guide_cg_locked")
                                style "renpy_story_guide_subheading"
                                align (.5, .5)
                                substitute False
                    if len(variants) > 1:
                        hbox:
                            spacing 12
                            textbutton renpy_story_guide.tr("上一张", "Previous"):
                                id "renpy_story_guide_cg_previous"
                                style "renpy_story_guide_button"
                                substitute False
                                sensitive variant_index > 0
                                action SetScreenVariable("art_variant", variant_index - 1)
                            text "{} / {}".format(variant_index + 1, len(variants)):
                                style "renpy_story_guide_small"
                                yalign .5
                            textbutton renpy_story_guide.tr("下一张", "Next"):
                                id "renpy_story_guide_cg_next"
                                style "renpy_story_guide_button"
                                substitute False
                                sensitive variant_index + 1 < len(variants)
                                action SetScreenVariable("art_variant", variant_index + 1)
                    if replays:
                        for index, (caption, replay) in enumerate(replays):
                            button:
                                id "renpy_story_guide_replay_" + str(index)
                                style "renpy_story_guide_button"
                                action replay
                                text caption:
                                    style "renpy_story_guide_button_text"
                                    substitute False
                        if any(action is None or not action.get_sensitive() for _, action in replays):
                            text renpy_story_guide.tr("看完对应剧情后可回放。", "Finish the corresponding scene to unlock replay.") style "renpy_story_guide_small"
                    text renpy_story_guide.art_condition(selected):
                        id "renpy_story_guide_cg_condition"
                        style "renpy_story_guide_text"
                        substitute False
                    if setting is not None:
                        text setting style "renpy_story_guide_small"
                    if selected in renpy_story_guide.start_points:
                        use renpy_story_guide_start(selected, records)
                    if checkpoint is not None:
                        textbutton renpy_story_guide.tr("在图上查看", "Show on map"):
                            style "renpy_story_guide_button"
                            action [ SetScreenVariable("selection", checkpoint), SetScreenVariable("recenter", checkpoint), SetScreenVariable("tab", "flow") ]


init offset = 20

style renpy_story_guide_heading is default:
    font renpy_story_guide.theme("interface_text_font", style.default.font)
    color "#ffffff"
    size 53

style renpy_story_guide_subheading is renpy_story_guide_heading:
    size 33

style renpy_story_guide_text is renpy_story_guide_heading:
    size 27
    color "#e6dfea"

style renpy_story_guide_small is renpy_story_guide_text:
    size 22
    color "#c4b8cb"

style renpy_story_guide_nav is button:
    background None
    xminimum 222
    yminimum 55

style renpy_story_guide_nav_text is renpy_story_guide_heading:
    size 34
    idle_color renpy_story_guide.theme("idle_color", "#b5b1b8")
    selected_color renpy_story_guide.theme("selected_color", "#ffffff")
    hover_color renpy_story_guide.theme("hover_color", "#c184ff")

style renpy_story_guide_panel is empty:
    background Solid("#141118e8")
    padding (16, 16)

style renpy_story_guide_button is button:
    background Solid("#302139")
    hover_background Solid("#563663")
    selected_background Solid("#593273")
    padding (13, 7)

style renpy_story_guide_button_text is renpy_story_guide_text:
    size 24
    hover_color "#ffffff"
    selected_color "#ffffff"

style renpy_story_guide_node is renpy_story_guide_button:
    background Solid("#2a2030")
    hover_background Solid("#493253")
    selected_background Solid("#563166")

style renpy_story_guide_node_text is renpy_story_guide_text:
    size 24

style renpy_story_guide_traced_node is renpy_story_guide_node:
    background Solid("#51401f")
    hover_background Solid("#66512a")
    selected_background Solid("#71572e")

style renpy_story_guide_preview_node is renpy_story_guide_node:
    background Solid("#251b2e")
    hover_background Solid("#51315e")
    selected_background Solid("#633880")

style renpy_story_guide_preview_node_text is renpy_story_guide_node_text:
    color "#dfcbe8"

style renpy_story_guide_badge is renpy_story_guide_small:
    size 19

style renpy_story_guide_locked is empty:
    background Solid("#25202a")
    padding (10, 10)
