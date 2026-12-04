#!/usr/bin/env python3
"""Validate the guide data contract and, optionally, its local source anchors."""

import argparse
import json
import re
import sys
from pathlib import Path, PurePosixPath


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, f"Duplicate key: {key!r}.")
        data[key] = value
    return data


def object_at(value, name):
    require(isinstance(value, dict), f"{name} must be an object.")
    return value


def text_pair(value, name):
    require(
        isinstance(value, list) and len(value) == 2
        and all(isinstance(text, str) and text.strip() for text in value),
        f"{name} must contain two non-empty language strings.",
    )


def image_names(value, name):
    require(
        isinstance(value, list) and value and all(isinstance(item, str) and item.strip() for item in value),
        f"{name} must list non-empty Ren'Py image names.",
    )
    require(len({tuple(item.split()) for item in value}) == len(value), f"{name} contains duplicate image names.")


def resource(value, name, game_dir):
    require(isinstance(value, str) and value, f"{name} must be a relative resource path.")
    path = PurePosixPath(value)
    require(
        bool(path.parts) and not path.is_absolute() and ".." not in path.parts
        and "\\" not in value and ":" not in value,
        f"{name} must point inside game/ using forward slashes.",
    )
    if game_dir is None:
        return None
    local = game_dir.joinpath(*path.parts).resolve()
    require(local.is_relative_to(game_dir) and local.is_file(), f"Missing {name}: {value}.")
    return local


def edge_list(value, columns, name, *, backward=False):
    require(isinstance(value, list), f"{name} must be an array.")
    edges = set()
    for edge in value:
        require(
            isinstance(edge, list) and len(edge) == 2 and all(isinstance(point, str) and point in columns for point in edge),
            f"Invalid node reference in {name}: {edge!r}.",
        )
        start, end = edge
        ordered = columns[start] > columns[end] if backward else columns[start] < columns[end]
        direction = "backward" if backward else "forward"
        require(ordered, f"Edge {start!r} → {end!r} in {name} must go {direction}.")
        require((start, end) not in edges, f"Duplicate edge in {name}: {edge!r}.")
        edges.add((start, end))
    return edges


def validate_walkthrough(data, nodes, edges):
    if "walkthrough" not in data:
        return
    walk = object_at(data["walkthrough"], "walkthrough")
    sections = walk.get("sections")
    require(isinstance(sections, list) and sections, "walkthrough.sections must list chapters.")
    chapter_for = {}
    for i, chapter in enumerate(sections):
        object_at(chapter, "walkthrough chapter")
        require(isinstance(chapter.get("name"), str) and chapter["name"].strip(), "A chapter needs a name.")
        ids = chapter.get("nodes")
        require(isinstance(ids, list) and ids, "A walkthrough chapter is empty.")
        for key in ids:
            require(isinstance(key, str) and key in nodes and key not in chapter_for, f"Unknown or repeated chapter node {key!r}.")
            chapter_for[key] = i
    entry = walk.get("entry")
    require(entry in chapter_for, "walkthrough.entry must be in a chapter.")
    facts = object_at(walk.get("facts"), "walkthrough.facts")
    clocks = object_at(walk.get("clocks"), "walkthrough.clocks")
    for key, fact in facts.items():
        object_at(fact, key)
        require(isinstance(fact.get("label"), str) and fact["label"].strip(), f"Missing label for fact {key}.")
    successors = {}
    for name, meta in object_at(walk.get("links"), "walkthrough.links").items():
        pair = tuple(name.split(">"))
        require(len(pair) == 2 and pair in edges and all(k in chapter_for for k in pair), f"Invalid walkthrough edge {name}.")
        left, right = pair
        require(chapter_for[left] <= chapter_for[right], f"Chapter order reverses {name}.")
        object_at(meta, name)
        require("condition" not in meta or meta["condition"] in facts, f"Unknown route condition on {name}.")
        successors.setdefault(left, []).append(right)
    reached = {entry}
    for key in sorted(chapter_for, key=lambda k: nodes[k]["column"]):
        if key in reached:
            reached.update(successors.get(key, ()))
        options = object_at(nodes[key].get("walk", {}), f"nodes.{key}.walk")
        if "save" in options:
            text_pair(options["save"], f"nodes.{key}.walk.save (heading and reason)")
        if "hours" in options:
            h = options["hours"]
            require(isinstance(h, list) and len(h) == 2 and all(type(x) is int and 0 <= x <= 23 for x in h), f"Invalid hours on {key}.")
        if "due" in options:
            due = object_at(options["due"], f"nodes.{key}.walk.due")
            require(due.get("clock") in clocks and type(due.get("days")) is int and due["days"] >= 0, f"Invalid due date on {key}.")
        if "clockStart" in options:
            require(options["clockStart"] in clocks, f"Unknown clock on {key}.")
        if "result" in options:
            require(options["result"] in facts, f"Unknown route result on {key}.")
        rule = options.get("dayRule")
        if rule is not None:
            object_at(rule, f"nodes.{key}.walk.dayRule")
            require(rule.get("fact") in facts and all(type(rule.get(k)) is int and rule[k] >= 0 for k in ("yes", "no")), f"Invalid conditional day on {key}.")
    require(set(chapter_for) == reached, f"Unreachable chapter nodes: {sorted(set(chapter_for)-reached)}.")


def validate_route_styles(data, connections):
    claimed = set()
    for name, style in object_at(data.get("route_styles", {}), "route_styles").items():
        object_at(style, f"route_styles.{name}")
        require(isinstance(style.get("color"), str) and re.fullmatch(r"#[0-9a-fA-F]{6}", style["color"]), f"Invalid route colour on {name}.")
        if "label" in style:
            text_pair(style["label"], f"route_styles.{name}.label")
        pairs = style.get("edges")
        require(isinstance(pairs, list) and pairs, f"Missing route edges on {name}.")
        owned = set()
        for pair in pairs:
            require(isinstance(pair, list) and len(pair) == 2 and all(isinstance(k,str) for k in pair) and tuple(pair) in connections, f"Unknown route edge on {name}.")
            edge = tuple(pair)
            require(edge not in claimed, f"Duplicate colour assignment for {edge}.")
            owned.add(edge)
            claimed.add(edge)
        triggers = style.get("select_on", [])
        require(isinstance(triggers, list), f"Invalid select_on for {name}.")
        if triggers or "exclusive_group" in style:
            group = style.get("exclusive_group")
            require(isinstance(group,str) and group.strip(), f"Missing exclusive_group for {name}.")
        for pair in triggers:
            require(isinstance(pair,list) and all(isinstance(k,str) for k in pair) and tuple(pair) in owned, f"Unknown selection edge on {name}.")


def validate(data, game_dir=None):
    data = object_at(data, "guide")
    require(type(data.get("schema_version")) is int and data["schema_version"] == 1, "Expected schema_version 1.")
    chapter = object_at(data["chapter"], "chapter")
    for key in ("title", "no_suitable_save"):
        text_pair(chapter[key], f"chapter.{key}")
    gallery = object_at(data.get("gallery", {}), "gallery")
    mode = gallery.get("mode", "native")
    require(mode in ("native", "fallback"), "gallery.mode must be native or fallback.")
    replay_mode = gallery.get("story_replay", "native")
    require(replay_mode in ("native", "fallback"), "gallery.story_replay must be native or fallback.")
    entry_screen = gallery.get("entry_screen")
    require(entry_screen is None or isinstance(entry_screen, str) and bool(entry_screen.strip()),
            "gallery.entry_screen must name the original gallery screen.")
    naming = object_at(data.get("save_naming", {}), "save_naming").get("mode", "native")
    require(naming in ("native", "local"), "save_naming.mode must be native or local.")
    language = data.get("chinese_language", "chinese")
    require(language is None or isinstance(language, str) and bool(language.strip()), "Invalid chinese_language.")
    entries = data.get("entry_labels", [])
    require(isinstance(entries, list) and all(isinstance(entry, str) and entry for entry in entries), "entry_labels must list labels.")

    settings = object_at(data.get("settings", {}), "settings")
    for key, setting in settings.items():
        setting = object_at(setting, f"settings.{key}")
        preference = setting.get("preference")
        require(isinstance(preference, str) and preference.isidentifier(), f"Invalid settings.{key}.preference.")
        for state in ("enabled", "disabled"):
            text_pair(setting[state], f"settings.{key}.{state}")

    nodes = object_at(data["nodes"], "nodes")
    cgs = object_at(data.get("cgs", {}), "cgs")
    require(nodes and "locked" not in nodes, "Provide story nodes and reserve the ID 'locked'.")
    require(not (nodes.keys() & cgs.keys()), "Node IDs and CG IDs must be distinct.")
    columns = {}
    ranges = {}
    by_file = {}
    line_counts = {}
    for key, node in nodes.items():
        node = object_at(node, f"nodes.{key}")
        for field in ("title", "description"):
            text_pair(node[field], f"nodes.{key}.{field}")
        column = node["column"]
        require(type(column) is int and column >= 0, f"nodes.{key}.column must be a nonnegative integer.")
        require(type(node.get("is_choice", False)) is bool, f"nodes.{key}.is_choice must be Boolean.")
        columns[key] = column
        source = object_at(node["source"], f"nodes.{key}.source")
        filename = source["file"]
        local = resource(filename, f"nodes.{key}.source.file", game_dir)
        require(PurePosixPath(filename).suffix == ".rpy", f"Expected original .rpy source for {key!r}.")
        lines = source["lines"]
        require(
            isinstance(lines, list) and len(lines) == 2 and all(type(line) is int for line in lines) and 1 <= lines[0] <= lines[1],
            f"Invalid inclusive line range for {key!r}.",
        )
        start, end = lines
        if local is not None:
            if local not in line_counts:
                line_counts[local] = len(local.read_text(encoding="utf-8-sig").splitlines())
            require(end <= line_counts[local], f"Source range for {key!r} exceeds {filename}.")
        ranges[key] = (start, end)
        by_file.setdefault(filename, []).append((start, end, key))

    for filename, file_ranges in by_file.items():
        sorted_ranges = sorted(file_ranges)
        for previous, current in zip(sorted_ranges, sorted_ranges[1:]):
            require(previous[1] < current[0], f"Overlapping source ranges for {previous[2]!r} and {current[2]!r} in {filename}.")

    edges = edge_list(data["edges"], columns, "edges")
    previews = edge_list(data.get("preview_edges", []), columns, "preview_edges")
    require(previews <= edges, "Each preview edge must also exist in edges.")
    loops = edge_list(data.get("loop_edges", []), columns, "loop_edges", backward=True)
    for option, choice in loops:
        require((choice, option) in edges and nodes[choice].get("is_choice"),
                f"Loop {option!r} → {choice!r} must return an option to its choice.")
    bypasses = data.get("conditional_bypasses", [])
    require(isinstance(bypasses, list), "conditional_bypasses must be an array.")
    declared_bypasses = set()
    for branch in bypasses:
        require(isinstance(branch, list) and len(branch) == 3 and all(isinstance(point, str) and point in nodes for point in branch),
                f"Invalid nodes in conditional bypass: {branch!r}.")
        origin, scene, join = branch
        require({(origin, scene), (origin, join), (scene, join)} <= edges,
                f"Conditional bypass {branch!r} needs both routes and their shared continuation.")
        require((origin, join) not in declared_bypasses, f"Duplicate direct route in conditional_bypasses: {branch!r}.")
        declared_bypasses.add((origin, join))
    for key, node in nodes.items():
        parent = node.get("parent_choice")
        if parent is not None:
            require(
                isinstance(parent, str) and (parent, key) in edges and nodes[parent].get("is_choice"),
                f"nodes.{key}.parent_choice must reference a preceding choice connected by an edge.",
            )

    for key, cg in cgs.items():
        cg = object_at(cg, f"cgs.{key}")
        for field in ("title", "route", "condition"):
            text_pair(cg[field], f"cgs.{key}.{field}")
        require(isinstance(cg["node"], str) and cg["node"] in nodes, f"Unknown story node for CG {key!r}.")
        require(type(cg.get("requires_setting", False)) is bool, f"cgs.{key}.requires_setting must be Boolean.")
        checkpoints = cg.get("map_checkpoints", [])
        require(
            isinstance(checkpoints, list) and all(isinstance(point, str) and point in nodes for point in checkpoints),
            f"Invalid map checkpoints for CG {key!r}.",
        )
        if mode == "fallback":
            resource(cg.get("asset"), f"cgs.{key}.asset", game_dir)
        if "image_names" in cg:
            image_names(cg["image_names"], f"cgs.{key}.image_names")
        replays = cg.get("replays", [])
        require(isinstance(replays, list), f"cgs.{key}.replays must be an array.")
        if replays:
            require(replay_mode == "fallback", f"Set gallery.story_replay to fallback to declare replays for {key!r}.")
        for entry in replays:
            entry = object_at(entry, f"cgs.{key}.replays entry")
            text_pair(entry.get("title"), f"cgs.{key}.replays title")
            label = entry.get("label")
            require(isinstance(label, str) and bool(label.strip()), f"Missing replay label for {key!r}.")
            if "seen_images" in entry:
                image_names(entry["seen_images"], f"cgs.{key}.replays seen_images")

    for items in (nodes, cgs):
        for key, item in items.items():
            setting = item.get("setting")
            if setting is not None or item.get("requires_setting"):
                require(isinstance(setting, str) and setting in settings, f"Unknown setting for {key!r}.")
            start_points = object_at(item.get("start", {}), f"{key}.start")
            for point, maximum in start_points.items():
                require(point in ranges, f"Unknown start point {point!r} for {key!r}.")
                start, end = ranges[point]
                require(maximum is None or type(maximum) is int and start <= maximum <= end, f"Save cutoff for {key!r} is outside {point!r}.")

    notices = object_at(data.get("route_notices", data.get("hidden_routes", {})), "route_notices")
    for target, checkpoint in notices.items():
        require(target in nodes and isinstance(checkpoint, str) and checkpoint in nodes
                and columns[checkpoint] < columns[target] and checkpoint in nodes[target].get("start", {}),
                f"Route notice {target!r} must reference an earlier checkpoint in its start rules.")

    validate_walkthrough(data, nodes, edges)
    validate_route_styles(data, edges | loops)
    return len(nodes), len(edges | loops), len(cgs), mode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("guide", type=Path)
    parser.add_argument("--game-dir", type=Path, help="Check source and fallback CG files in this game/ directory.")
    args = parser.parse_args()
    try:
        game_dir = args.game_dir.resolve(strict=True) if args.game_dir else None
        require(game_dir is None or game_dir.is_dir(), "--game-dir must be a directory.")
        with args.guide.open(encoding="utf-8-sig") as source:
            data = json.load(source, object_pairs_hook=unique_object)
        nodes, edges, cgs, mode = validate(data, game_dir)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print(f"Invalid guide: {error}", file=sys.stderr)
        return 1
    print(f"Valid guide: {nodes} nodes, {edges} edges, {cgs} CGs, gallery={mode}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
