# Optional companion to story_guide.rpy. Its data and coordinates are local to this guide.
default renpy_story_guide_walk_last = None
default renpy_story_guide_walk_edges = frozenset()
default renpy_story_guide_walk_seen = frozenset()

init 12 python in renpy_story_guide:
    from renpy.display.core import Displayable as RPGDisplayable
    from renpy.display.render import Render as RPGRender
    import store as rpg_store
    from collections import defaultdict

    rpg_data = guide_data.get("walkthrough", {})
    rpg_sections = rpg_data.get("sections", ())
    rpg_meta = {tuple(k.split(">", 1)): v for k, v in rpg_data.get("links", {}).items()}
    rpg_order = sorted(nodes, key=lambda key: nodes[key]["column"])
    rpg_main = {key for section in rpg_sections for key in section["nodes"]}
    rpg_common = "#747d83"
    rpg_palette = ("#ae83d3", "#49a995", "#da83a1", "#cbab5e", "#92a3db", "#83bb72", "#de9279", "#64b9c8")
    rpg_card_w, rpg_card_h = 196, 90
    rpg_view_w, rpg_map_h = 940, 490

    def rpg_index():
        outgoing = defaultdict(list)
        for a, b in rpg_meta:
            outgoing[a].append(b)
        conditions = dict.fromkeys(v["condition"] for v in rpg_meta.values() if v.get("condition"))
        types = defaultdict(set)
        owners = defaultdict(list)
        for i, condition in enumerate(conditions):
            fact = rpg_data.get("facts", {}).get(condition, {})
            color = fact.get("color") or ("#5aace8", "#ed9a55")[i % 2]
            types[rpg_data["entry"]].add(condition)
            for a in rpg_order:
                if condition not in types[a]:
                    continue
                for b in outgoing[a]:
                    required = rpg_meta[a,b].get("condition") or nodes[b].get("walk", {}).get("result")
                    if required and required != condition:
                        continue
                    types[b].add(condition)
                    owners[a,b].append((color, fact.get("label", condition)))
        tags = {edge: value if len(value) < len(conditions) else [] for edge, value in owners.items()}
        families = {}
        side_edges = [edge for edge in guide_data.get("edges", ()) if tuple(edge) not in rpg_meta]
        for network in (rpg_meta, side_edges):
            arrivals, departures = defaultdict(list), defaultdict(list)
            for a, b in network:
                departures[a].append(b)
            for a in rpg_order:
                options = departures[a]
                parents = arrivals[a]
                shared = [tag for tag in parents[0] if all(tag in p for p in parents)] if parents else []
                fork = len(options) > 1 and not all(rpg_meta.get((a,b), {}).get("condition") or nodes[b].get("walk", {}).get("result") for b in options)
                signature = tuple(sorted(options))
                if fork and signature not in families:
                    offset = len(families) * 2
                    families[signature] = {b:(rpg_palette[(offset+i) % len(rpg_palette)], rpg_meta.get((a,b), {}).get("label") or nodes[b]["title"][0], signature) for i,b in enumerate(options)}
                continuing = sum(not nodes[b].get("walk", {}).get("terminal") for b in options)
                for b in options:
                    local = [families[signature][b]] if fork else []
                    tags[a,b] = tags.get((a,b), []) + shared + local
                    arrivals[b].append(shared if local and continuing == 1 and not nodes[b].get("walk", {}).get("terminal") else shared + local)
        return types, {edge:(v[-1][0],v[-1][1]) for edge,v in tags.items() if v}

    def rpg_layout(sections, links):
        parents = defaultdict(list)
        for a,b in links:
            parents[b].append(a)
        positions, bands = {}, []
        offset = 0
        for section in sections:
            keys = sorted(section["nodes"], key=lambda k:nodes[k]["column"])
            if not keys:
                continue
            cols, groups = {}, defaultdict(list)
            for key in keys:
                col = max((cols[a]+1 for a in parents[key] if a in cols), default=0)
                cols[key] = col
                groups[col].append(key)
            bands.append((offset*238+16,section["name"],keys[0]))
            for col, group in groups.items():
                group.sort(key=lambda k:nodes[k].get("walk", {}).get("lane", 1))
                for row,key in enumerate(group):
                    spacing = min(117, 335 // max(1,len(group)-1))
                    positions[key] = ((offset+col)*238+16, int(206+(row-(len(group)-1)*.5)*spacing))
            offset += max(cols.values())+1
        lines = {}
        rail_ends = []
        for a,b in links:
            x1,y1 = positions[a]
            x2,y2 = positions[b]
            x1 += rpg_card_w
            y1 += rpg_card_h//2
            y2 += rpg_card_h//2
            if x2-x1 > 80 and any(x1 < x < x2 and y-5 <= y1 <= y+rpg_card_h+5 for x,y in positions.values()):
                lane = next((i for i,end in enumerate(rail_ends) if end < x1),len(rail_ends))
                if lane == len(rail_ends):
                    rail_ends.append(x2)
                else:
                    rail_ends[lane] = x2
                rail = rpg_map_h-8-lane*6
                lines[a,b] = ((x1,y1),(x1+12,y1),(x1+12,rail),(x2-12,rail),(x2-12,y2),(x2-2,y2))
            else:
                mid = x2-18 if x2-x1 > 80 else (x1+x2)//2
                lines[a,b] = ((x1,y1),(mid,y1),(mid,y2),(x2-2,y2))
        return positions, bands, lines, max(rpg_view_w,offset*238+10)

    rpg_types, rpg_styles = rpg_index() if rpg_sections else ({},{})
    rpg_chart = rpg_layout(rpg_sections,rpg_meta) if rpg_sections else None

    def rpg_context():
        if renpy.store.main_menu:
            return {}
        adapter = globals().get("rpg_game_context")
        return adapter() if adapter else {}

    def rpg_location():
        point = None if renpy.store.main_menu else position()
        state = rpg_context()
        objective = state.get("objective")
        return (objective if objective in rpg_main else point if point in rpg_main else None), state

    def rpg_short(key):
        return nodes[key].get("walk", {}).get("short", title(key)) if tr(True,False) else title(key)

    def rpg_active_chart(key):
        if key in rpg_main or key not in nodes:
            return rpg_chart
        edges_here = {tuple(edge) for edge in guide_data["edges"] if key in edge}
        parents = {a for a,b in edges_here if b==key}
        edges_here.update((a,b) for a,b in guide_data["edges"] if a in parents and (a,b) not in rpg_meta)
        ids = {key}.union(k for edge in edges_here for k in edge)
        return rpg_layout([dict(name=tr("支线走法","Side routes"),nodes=ids)],sorted(edges_here))

    def rpg_offset(key):
        chart = rpg_active_chart(key)
        return max(0,min(chart[3]-rpg_view_w,chart[0].get(key,(0,0))[0]-rpg_view_w//3))

    def rpg_track():
        if not in_story():
            return
        key = position()
        if key not in rpg_main or key == rpg_store.renpy_story_guide_walk_last:
            return
        confirm = globals().get("rpg_observed_point")
        if confirm and not confirm(key):
            return
        previous = rpg_store.renpy_story_guide_walk_last
        rpg_store.renpy_story_guide_walk_last = key
        rpg_store.renpy_story_guide_walk_seen |= frozenset((key,))
        if (previous,key) in rpg_meta:
            rpg_store.renpy_story_guide_walk_edges |= frozenset(((previous,key),))

    if rpg_sections:
        renpy.config.start_interact_callbacks.append(rpg_track)

    def rpg_history():
        if renpy.store.main_menu:
            return frozenset(), frozenset()
        old = getattr(renpy.game.context(0).info,"renpy_story_guide_run_route",())
        return (rpg_store.renpy_story_guide_walk_seen.union(old),
                rpg_store.renpy_story_guide_walk_edges.union(pair for pair in zip(old,old[1:]) if pair in rpg_meta))

    def rpg_reachable(current, state, side=False):
        reachable, paths = {current or rpg_data["entry"]}, set()
        branch = state.get("route")
        blocked = state.get("blocked", ())
        for a,b in sorted(guide_data["edges"] if side else rpg_meta,key=lambda edge:nodes[edge[0]]["column"]):
            condition = rpg_meta.get((a,b),{}).get("condition") or nodes[b].get("walk",{}).get("result")
            if a not in reachable or (a,b) in blocked or (branch and condition and condition != branch):
                continue
            reachable.add(b)
            paths.add((a,b))
        return reachable, paths

    def rpg_wait(key,state):
        walk = nodes[key].get("walk",{})
        for flag,label in walk.get("checks",()):
            if state.get("facts",{}).get(flag) is False:
                return tr("前置 · ","First · ")+label
        day,hour=state.get("day"),state.get("hour")
        rule=walk.get("dayRule",{})
        minimum=walk.get("minDay",0)
        if rule and rule["fact"] in state.get("facts",{}):
            minimum=max(minimum,rule["yes"] if state["facts"][rule["fact"]] else rule["no"])
        due=walk.get("due",{})
        start=state.get("clocks",{}).get(due.get("clock"))
        if start is not None:
            minimum=max(minimum,start+due["days"])
        if day is not None and day<minimum:
            return tr("第 %d 天起可推进","Available from day %d") % minimum
        if walk.get("hours") and hour is not None:
            lo,hi=walk["hours"]
            if not (lo<=hour<=hi if lo<=hi else hour>=lo or hour<=hi):
                return tr("可触发时段 ","Available ")+("%02d:00–%02d:59" % (lo,hi))
        return ""

    class RPGRouteTile(RPGDisplayable):
        def __init__(self, origin, width, segments, walked, future, **kwargs):
            super(RPGRouteTile,self).__init__(**kwargs)
            self.origin,self.width,self.segments,self.walked,self.future = origin,width,segments,walked,future

        def render(self,width,height,st,at):
            result = RPGRender(self.width,rpg_map_h)
            canvas = result.canvas()
            for edge,points in self.segments:
                if points[-1][0]<self.origin or points[0][0]>self.origin+self.width:
                    continue
                color = rpg_styles.get(edge,(rpg_common,""))[0]
                solid = edge in self.walked
                if not solid and edge not in self.future:
                    color += "55"
                weight=4 if solid else 3
                for (x,y),(ex,ey) in zip(points,points[1:]):
                    x-=self.origin;ex-=self.origin
                    if solid:
                        canvas.line(color,(x,y),(ex,ey),weight)
                    elif x!=ex:
                        start=max(0,(-x)//14*14)
                        for step in range(start,min(ex-x,self.width-x)+1,14):
                            canvas.line(color,(x+step,y),(min(x+step+8,ex),ey),weight)
                    elif 0<=x<self.width:
                        direction=1 if ey>=y else -1
                        for step in range(0,abs(ey-y),14):
                            canvas.line(color,(x,y+direction*step),(x,y+direction*min(step+8,abs(ey-y))),weight)
                tip,y=points[-1];tip-=self.origin
                canvas.lines(color,False,[(tip-7,y-5),(tip,y),(tip-7,y+5)],weight)
            return result

        def event(self, ev, x, y, st):
            if not (0<=x<self.width and 0<=y<rpg_map_h and renpy.map_event(ev,"button_select")):
                return None
            x += self.origin
            for edge,points in reversed(self.segments):
                if points[0][0]-6 <= x <= points[-1][0]+6 and any(
                    min(x1,x2)-6<=x<=max(x1,x2)+6 and min(y1,y2)-6<=y<=max(y1,y2)+6
                    for (x1,y1),(x2,y2) in zip(points,points[1:])):
                    renpy.run(rpg_store.SetScreenVariable("rpg_selection",edge[1]))
                    break
            return None

    def rpg_pick(key, adjustment):
        return [rpg_store.SetScreenVariable("rpg_selection",key), rpg_store.SetScreenVariable("rpg_chapters",False),
                rpg_store.SetScreenVariable("rpg_focus",key)]

    def rpg_short_label(pair):
        return tr(*pair) if isinstance(pair,(tuple,list)) else pair

    def rpg_panel(selected, walked, future, chart, state):
        strokes = sorted(chart[2].items(), key=lambda item: 2 if item[0] in walked else 1 if item[0] in future else 0)
        chapter = next((s["name"] for s in rpg_sections if selected in s["nodes"]), "")
        options = sorted((b for a,b in chart[2] if a==selected),key=lambda b:(selected,b) not in future)
        other = [b for a,b in guide_data["edges"] if a==selected and (a,b) not in rpg_meta and b not in rpg_main]
        labels = {}
        for edge,points in strokes:
            a,b=edge
            meta=rpg_meta.get(edge,{})
            if (meta.get("label") or (rpg_styles.get(edge) and len(options)>1 and a==selected)) and b not in labels:
                color, name = rpg_styles.get(edge,(rpg_common,""))
                required = meta.get("condition") or nodes[b].get("walk",{}).get("result")
                label = meta.get("label") or name
                if required and state.get("route") and required != state["route"]:
                    label = tr("需 · ","Requires · ")+rpg_data["facts"][required]["label"]
                labels[b] = (color if edge in walked or edge in future else "#918798",label)
        return strokes,chapter,options,other,labels


screen renpy_story_guide_walkthrough(picked, chapter_menu, adjustment, focus_key):
    $ g = renpy_story_guide
    $ current, state = g.rpg_location()
    $ selected = picked if picked in g.nodes else (current or g.rpg_data["entry"])
    $ chart = g.rpg_active_chart(selected)
    $ positions, bands, lines, width = chart
    $ seen, walked = g.rpg_history()
    $ reachable, future = g.rpg_reachable(current,state,selected not in g.rpg_main)
    $ strokes, chapter, options, other, labels = g.rpg_panel(selected,walked,future,chart,state)
    $ entry = g.nodes[selected]
    $ walk = entry.get("walk",{})
    $ reason = g.rpg_wait(selected,state)
    if focus_key:
        timer .03 action [Function(adjustment.change,g.rpg_offset(focus_key)),SetScreenVariable("rpg_focus",None)]

    fixed:
        pos (435,160)
        xysize (1435,860)
        hbox:
            spacing 15
            textbutton g.tr("章节定位","Chapters") style "renpy_story_guide_button" action ToggleScreenVariable("rpg_chapters")
            textbutton g.tr("定位当前目标","Current objective") style "renpy_story_guide_button" sensitive (current is not None) action g.rpg_pick(current,adjustment)
            if state.get("day") is not None:
                text (g.tr("第 %d 天","Day %d") % state["day"] + "   %02d:00" % state["hour"]) style "renpy_story_guide_text" yalign .5
        frame:
            style "renpy_story_guide_panel"
            pos (0,85)
            xysize (976,675)
            vbox:
                spacing 14
                text g.tr("实线 已走过　·　虚线 未走过　·　淡色 当前路线不可达","Solid: travelled   ·   Dashed: untravelled   ·   Faded: unavailable") style "renpy_story_guide_small"
                text g.tr("灰色 公共路线　·　彩色 分支路线","Grey: shared route   ·   Colour: branch") style "renpy_story_guide_small"
                viewport:
                    id "rpg_map_view"
                    xysize (g.rpg_view_w,g.rpg_map_h+24)
                    xadjustment adjustment
                    draggable True
                    mousewheel "horizontal"
                    scrollbars "horizontal"
                    fixed:
                        xysize (width,g.rpg_map_h)
                        for origin in range(0,width,512):
                            add g.RPGRouteTile(origin,min(512,width-origin),strokes,walked,future) pos (origin,0)
                        for x,heading,first in bands:
                            text g.rpg_short_label(heading) pos (x,4) style "renpy_story_guide_small"
                        for key,(x,y) in positions.items():
                            $ marker = "● " if key==current and not main_menu else "✓ " if key in seen else ""
                            if key in labels:
                                text labels[key][1] pos (x,y-23) xsize g.rpg_card_w size 16 color labels[key][0] style "renpy_story_guide_small" text_align .5
                            button:
                                id "rpg_node_"+key
                                style "renpy_story_guide_button"
                                pos (x,y)
                                xysize (g.rpg_card_w,g.rpg_card_h)
                                background Solid("#285940" if key==current else "#53435c" if key==selected else "#362e3d" if key in reachable or key in seen else "#26232a")
                                action SetScreenVariable("rpg_selection",key)
                                vbox:
                                    align (.5,.5)
                                    text (marker+g.rpg_short(key)) style "renpy_story_guide_button_text" size 20 xalign .5 text_align .5
                                    if g.nodes[key].get("walk",{}).get("save"):
                                        text g.tr("存档点","Save point") style "renpy_story_guide_small" size 16 color "#f3cd81" xalign .5
        frame:
            pos (992,85)
            xysize (443,675)
            style "renpy_story_guide_panel"
            viewport:
                id "rpg_details"
                mousewheel True
                draggable True
                scrollbars "vertical"
                vbox:
                    xsize 373
                    spacing 12
                    text g.rpg_short_label(chapter) style "renpy_story_guide_small"
                    text g.rpg_short(selected) style "renpy_story_guide_subheading"
                    if walk.get("place") and g.tr(True,False):
                        text walk["place"] style "renpy_story_guide_small"
                    if state.get("route") in g.rpg_data.get("facts",{}):
                        text (g.tr("本档路线 · ","Save route · ")+g.rpg_data["facts"][state["route"]]["label"]) style "renpy_story_guide_small"
                    for name in state.get("route_names",()):
                        text name style "renpy_story_guide_small"
                    if reason:
                        text reason style "renpy_story_guide_text" color "#f3cd81"
                    if options:
                        text g.tr("下一站 · 点选查看","Next · select to inspect") style "renpy_story_guide_small"
                    for dest in options:
                        $ pair = (selected,dest)
                        $ color, branch_name = g.rpg_styles.get(pair,(g.rpg_common,""))
                        $ label = g.rpg_meta.get(pair,{}).get("label") or branch_name
                        $ prefix = (label+" → ") if label else ""
                        textbutton (prefix+g.rpg_short(dest)):
                            style "renpy_story_guide_button"
                            text_size 20
                            text_color (color if pair in future or pair in walked else "#aba2ae")
                            action g.rpg_pick(dest,adjustment)
                    if walk.get("save") and g.tr(True,False):
                        text ("⚑ "+walk["save"][0]+"\n"+walk["save"][1]) style "renpy_story_guide_text" color "#f3cd81"
                    text g.details(selected).split("\n存档提醒：")[0] style "renpy_story_guide_text" size 24
                    for dest in other:
                        textbutton (g.tr("支线 · ","Side route · ")+g.title(dest)) style "renpy_story_guide_button" text_size 19 action SetScreenVariable("rpg_selection",dest)
        if chapter_menu:
            frame:
                pos (0,65)
                xsize 966
                background Solid("#221d29fc")
                padding (20,20)
                vpgrid:
                    cols 3
                    spacing 8
                    xysize (916,360)
                    mousewheel True
                    draggable True
                    for x,heading,first in g.rpg_chart[1]:
                        textbutton g.rpg_short_label(heading) style "renpy_story_guide_button" xsize 291 text_size 20 action g.rpg_pick(first,adjustment)
