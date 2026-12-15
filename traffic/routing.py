"""Suggest alternative routes to drivers.

The city is a graph: points (junctions) connected by road segments.
Each segment is watched by a camera, so we know its color.

Travel time on a segment = length / typical speed for its color:
      GREEN 40 km/h,  YELLOW 20 km/h,  RED 7 km/h,  unknown 30 km/h

Then Dijkstra's algorithm (the classic "shortest path" method used by
GPS apps) finds the FASTEST route right now. If it is different from the
normal (shortest-distance) route, we show it as the suggested alternative.
"""
import heapq
import itertools

SPEED_KMH = {"GREEN": 40, "YELLOW": 20, "RED": 7, None: 30, "OFFLINE": 30}


def build_graph(network, statuses):
    """statuses: {camera_id: 'GREEN'/'YELLOW'/'RED'} -> adjacency list."""
    graph = {n: [] for n in network["nodes"]}
    for e in network["edges"]:
        status = statuses.get(e["camera"])
        minutes = e["km"] / SPEED_KMH.get(status, 30) * 60
        info = {"km": e["km"], "minutes": minutes, "status": status, "camera": e["camera"]}
        # Roads go both ways
        graph[e["from"]].append((e["to"], info))
        graph[e["to"]].append((e["from"], info))
    return graph


def dijkstra(graph, start, end, weight="minutes"):
    """Return (list of nodes, list of segment infos) for the best path, or (None, None)."""
    counter = itertools.count()   # tie-breaker so Python never compares two paths
    queue = [(0.0, next(counter), start, [start], [])]
    visited = set()
    while queue:
        cost, _, node, path, segs = heapq.heappop(queue)
        if node == end:
            return path, segs
        if node in visited:
            continue
        visited.add(node)
        for nxt, info in graph[node]:
            if nxt not in visited:
                heapq.heappush(queue, (cost + info[weight], next(counter), nxt,
                                       path + [nxt], segs + [info]))
    return None, None


def segment_coords(network, a, b):
    """[lat, lon] points from junction a to b along the real street (road_shapes.json),
    or a straight line when no shape was downloaded (tools/fetch_road_shapes.py)."""
    shapes = network.get("shapes", {})
    if f"{a}-{b}" in shapes:
        pts = shapes[f"{a}-{b}"]["points"]
    elif f"{b}-{a}" in shapes:
        pts = shapes[f"{b}-{a}"]["points"][::-1]
    else:
        pts = []
    node = lambda n: [network["nodes"][n]["lat"], network["nodes"][n]["lon"]]
    return [node(a), *pts, node(b)]


def _describe(network, path, segs):
    coords = [p for a, b in zip(path, path[1:]) for p in segment_coords(network, a, b)]
    return {
        "nodes": path,
        "names": [network["nodes"][n]["name"] for n in path],
        "coords": coords or [[network["nodes"][path[0]]["lat"], network["nodes"][path[0]]["lon"]]],
        "stops": [[network["nodes"][n]["lat"], network["nodes"][n]["lon"]] for n in path],
        "km": round(sum(s["km"] for s in segs), 2),
        "minutes": round(sum(s["minutes"] for s in segs), 1),
        "statuses": [s["status"] for s in segs],
        "has_red": any(s["status"] == "RED" for s in segs),
    }


def suggest_route(network, statuses, start, end):
    """Compare the usual route with the fastest route right now."""
    graph = build_graph(network, statuses)
    usual_path, usual_segs = dijkstra(graph, start, end, weight="km")
    best_path, best_segs = dijkstra(graph, start, end, weight="minutes")
    if usual_path is None:
        return {"error": "no route"}
    usual = _describe(network, usual_path, usual_segs)
    best = _describe(network, best_path, best_segs)
    alternative = best["nodes"] != usual["nodes"]
    return {
        "usual": usual,
        "suggested": best,
        "is_alternative": alternative,
        "minutes_saved": round(usual["minutes"] - best["minutes"], 1) if alternative else 0.0,
    }
