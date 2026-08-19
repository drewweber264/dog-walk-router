"""Dijkstra search over the scored graph: target-distance route selection,
true-loop return legs, and diverse multi-candidate generation."""
import heapq

from .geo import haversine_m
from .scoring import is_calm

# How hard to discourage re-treading edges. Applied as a cost multiplier.
RETURN_LEG_PENALTY = 8.0     # avoid literally retracing the outbound leg
CROSS_CANDIDATE_PENALTY = 4.0  # nudge later candidates toward different streets

AMENITY_NEARBY_THRESHOLD_M = 80.0


class RoutingError(Exception):
    pass


def dijkstra(graph, start_id, penalized_edges=None, penalty_factor=1.0):
    """Single-source shortest path by *cost*. Real walked length rides along
    for free as the cost-optimal parent pointers are built. Edges whose node
    pair appears in `penalized_edges` have their cost multiplied by
    `penalty_factor`, which is how we steer around already-used streets
    without ever fully disconnecting the graph."""
    penalized_edges = penalized_edges or set()

    dist_cost = {start_id: 0.0}
    dist_len = {start_id: 0.0}
    parent = {start_id: None}

    pq = [(0.0, start_id)]
    visited = set()

    while pq:
        d, u = heapq.heappop(pq)
        if u in visited:
            continue
        visited.add(u)

        for edge in graph.adj.get(u, []):
            v = edge.to
            if v in visited:
                continue
            cost = edge.cost
            if frozenset((u, v)) in penalized_edges:
                cost *= penalty_factor
            nd = d + cost
            if nd < dist_cost.get(v, float("inf")):
                dist_cost[v] = nd
                dist_len[v] = dist_len[u] + edge.length_m
                parent[v] = (u, edge)
                heapq.heappush(pq, (nd, v))

    return dist_cost, dist_len, parent


def _reconstruct(parent, node_id):
    """Walk parent pointers back to the root. Returns (node_ids, edges) root->node_id."""
    nodes = [node_id]
    edges = []
    cur = node_id
    while parent[cur] is not None:
        prev, edge = parent[cur]
        edges.append(edge)
        nodes.append(prev)
        cur = prev
    nodes.reverse()
    edges.reverse()
    return nodes, edges


def _edge_keys(nodes):
    return {frozenset((nodes[i], nodes[i + 1])) for i in range(len(nodes) - 1)}


def _pick_target_node(dist_cost, dist_len, start_id, target_len_m):
    """Among reachable nodes, pick the best-cost-per-meter one whose path
    length lands close to target_len_m, widening tolerance if needed."""
    candidates = None
    for tol in (0.1, 0.2, 0.35, 0.5):
        lo, hi = target_len_m * (1 - tol), target_len_m * (1 + tol)
        matches = [nid for nid, L in dist_len.items() if nid != start_id and lo <= L <= hi]
        if matches:
            candidates = matches
            break

    if candidates is None:
        reachable = [nid for nid in dist_len if nid != start_id]
        if not reachable:
            raise RoutingError("No walkable streets were found reachable from that address.")
        return min(reachable, key=lambda nid: abs(dist_len[nid] - target_len_m))

    return min(candidates, key=lambda nid: dist_cost[nid] / max(dist_len[nid], 1.0))


def _route_stats(graph, edges, node_ids):
    total_len = sum(e.length_m for e in edges) or 1.0
    calm_len = sum(e.length_m for e in edges if is_calm(e.highway))
    green_weighted = sum(e.length_m * e.green_score for e in edges)
    amenity_weighted = sum(e.length_m * e.amenity_score for e in edges)

    pts = [graph.nodes[n] for n in node_ids]
    nearby_amenities = []
    seen = set()
    for a in graph.amenity_points:
        key = (round(a["lat"], 6), round(a["lon"], 6), a["kind"])
        if key in seen:
            continue
        best = min(haversine_m(a["lat"], a["lon"], lat, lon) for lat, lon in pts)
        if best <= AMENITY_NEARBY_THRESHOLD_M:
            nearby_amenities.append(a)
            seen.add(key)

    return {
        "distance_m": total_len,
        "pct_calm_streets": round(100 * calm_len / total_len, 1),
        "pct_green_coverage": round(100 * green_weighted / total_len, 1),
        "pct_amenity_coverage": round(100 * amenity_weighted / total_len, 1),
        "nearby_amenities": nearby_amenities,
    }


def _coords(graph, node_ids):
    return [[graph.nodes[n][1], graph.nodes[n][0]] for n in node_ids]


def _find_single_route(graph, start_id, target_distance_m, mode, global_penalized):
    """Returns (coords, stats, used_edge_keys) for one route, steering away
    from `global_penalized` edges (streets already used by prior candidates)."""
    dist_cost, dist_len, parent = dijkstra(graph, start_id, global_penalized, CROSS_CANDIDATE_PENALTY)

    if mode == "roundtrip":
        leg_target = target_distance_m / 2
        turnaround = _pick_target_node(dist_cost, dist_len, start_id, leg_target)
        out_nodes, out_edges = _reconstruct(parent, turnaround)
        out_keys = _edge_keys(out_nodes)

        # Second pass, rooted at the turnaround, strongly avoiding the
        # outbound edges so the walk home isn't a carbon copy.
        return_penalized = global_penalized | out_keys
        _, _, parent2 = dijkstra(graph, turnaround, return_penalized, RETURN_LEG_PENALTY)
        if start_id not in parent2:
            # Turnaround can't get back at all (shouldn't happen on a
            # connected graph) - bail out to a plain retrace.
            back_nodes, back_edges = list(reversed(out_nodes)), list(reversed(out_edges))
        else:
            back_nodes, back_edges = _reconstruct(parent2, start_id)

        full_nodes = out_nodes + back_nodes[1:]
        full_edges = out_edges + back_edges
        used_keys = out_keys | _edge_keys(back_nodes)
        marker_key, marker_node = "turnaround", turnaround

    elif mode == "oneway":
        dest = _pick_target_node(dist_cost, dist_len, start_id, target_distance_m)
        full_nodes, full_edges = _reconstruct(parent, dest)
        used_keys = _edge_keys(full_nodes)
        marker_key, marker_node = "destination", dest
    else:
        raise RoutingError(f"Unknown mode: {mode}")

    coords = _coords(graph, full_nodes)
    stats = _route_stats(graph, full_edges, full_nodes)
    stats["target_distance_m"] = target_distance_m
    lat, lon = graph.nodes[marker_node]
    stats[marker_key] = [lon, lat]
    return coords, stats, used_keys


def find_routes(graph, start_id, target_distance_m, mode, k=3):
    """Generate up to k diverse route candidates, ranked best-first."""
    candidates = []
    global_penalized = set()

    for _ in range(k):
        coords, stats, used_keys = _find_single_route(
            graph, start_id, target_distance_m, mode, global_penalized
        )
        candidates.append({"coords": coords, "stats": stats})
        global_penalized = global_penalized | used_keys

    if not candidates:
        raise RoutingError("Couldn't find a route near that address.")
    return candidates
