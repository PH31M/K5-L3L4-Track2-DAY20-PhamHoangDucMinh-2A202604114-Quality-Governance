from collections import defaultdict, deque

from datetime import datetime

from lib.runevent import column_lineage_facet, dataset, to_wire
from lib.types import ColumnEdge, ColumnRef, DatasetRef, ImpactResult, RunContext


def reachable(origin: ColumnRef, edges: set[ColumnEdge]) -> dict[ColumnRef, list[ColumnRef]]:
    """Cấp sẵn: duyệt theo chiều rộng, trả {cột tới được: đường đi từ origin}, kể cả origin."""
    neighbors = defaultdict(list)
    for edge in sorted(edges):
        neighbors[edge.source].append(edge.target)
    visited = {origin: [origin]}
    queue = deque([origin])
    while queue:
        node = queue.popleft()
        for child in neighbors[node]:
            if child not in visited:
                visited[child] = visited[node] + [child]
                queue.append(child)
    return visited


def build_run_event(context: RunContext, event_type: str, inputs: list[DatasetRef],
                    outputs: list[DatasetRef], column_edges: list[ColumnEdge]) -> dict:
    """Nhận ngữ cảnh run, loại sự kiện, danh sách dataset vào, ra và cạnh cấp cột.
    Trả đối tượng RunEvent hợp lệ theo schema OpenLineage kèm facet thích hợp.
    FAIL và START không công bố output thành công. Dataset thiếu version bỏ qua facet version.
    Một job thành công có 2 sự kiện chung runId, START và COMPLETE, với input có thể mang delta:14.
    Helper: dataset(ref) hoặc dataset(ref, column_lineage_facet(ref, column_edges)) và
    to_wire(context, event_type, inputs, outputs). dataset tự thêm facet version khi ref.version có giá trị.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    if event_type not in {"START", "COMPLETE", "FAIL"}:
        raise ValueError("Loại sự kiện lineage chưa được hỗ trợ")
    sources = [dataset(ref) for ref in sorted(inputs)]
    # Chỉ COMPLETE công bố output thành công kèm ánh xạ cột; START và FAIL không có output.
    targets = ([dataset(ref, column_lineage_facet(ref, column_edges)) for ref in sorted(outputs)]
               if event_type == "COMPLETE" else [])
    return to_wire(context, event_type, sources, targets)


def trace_impact(events: list[dict], origin: ColumnRef, run_ids: set[str],
                 expected_edges: set[ColumnEdge]) -> ImpactResult:
    """Nhận RunEvent, cột gốc, tập runId của lô và tập cạnh kỳ vọng.
    Trả ImpactResult(coverage, observed_edges, impacts, paths):
    coverage là chuỗi "n/m"; observed_edges là danh sách ColumnEdge không trùng, đã sắp xếp;
    impacts là {"serving.orders_agent/order_status": "CONFIRMED_IMPACT" hoặc "POSSIBLE_IMPACT"},
    khóa dạng "<dataset>/<field>", không gồm origin; paths cùng khóa, giá trị là list[ColumnRef].
    Hàm reachable ở trên đã cấp phần duyệt đồ thị.
    Bỏ run thiếu terminal thành công. Đồ thị có thể lặp cạnh hoặc có chu trình.
    Quan sát 2 trong 3 cạnh kỳ vọng cho độ phủ 2/3. Đường phụ thuộc cạnh thiếu chỉ có thể là POSSIBLE_IMPACT.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch5 s45–s58, Ch7 s75–s77 và s96.
    """
    runs = defaultdict(list)
    for event in events:
        run_id = event.get("run", {}).get("runId")
        if run_id in run_ids:
            runs[run_id].append(event)
    observed = set()
    for run_events in runs.values():
        ordered = sorted(run_events, key=lambda e: (datetime.fromisoformat(e["eventTime"]),
                                                    e.get("eventType") != "START"))
        jobs = {(e["job"]["namespace"], e["job"]["name"]) for e in ordered}
        if [e.get("eventType") for e in ordered] != ["START", "COMPLETE"] or len(jobs) != 1:
            continue
        observed |= _edges(ordered[-1])
    expected = set(expected_edges)
    confirmed = reachable(origin, observed)
    possible = reachable(origin, observed | expected)
    impacts, paths = {}, {}
    for column in sorted(possible):
        if column == origin:
            continue
        key = f"{column.name}/{column.field}"
        if column in confirmed:
            impacts[key], paths[key] = "CONFIRMED_IMPACT", confirmed[column]
        else:
            impacts[key], paths[key] = "POSSIBLE_IMPACT", possible[column]
    return ImpactResult(f"{len(expected & observed)}/{len(expected)}", sorted(observed),
                        impacts, paths)


def _edges(event: dict) -> set[ColumnEdge]:
    edges = set()
    for output in event.get("outputs", []):
        facet = output.get("facets", {}).get("columnLineage") or {}
        for field, mapping in facet.get("fields", {}).items():
            target = ColumnRef(output["namespace"], output["name"], field)
            for source in mapping.get("inputFields", []):
                edges.add(ColumnEdge(ColumnRef(source["namespace"], source["name"], source["field"]),
                                     target))
    return edges
