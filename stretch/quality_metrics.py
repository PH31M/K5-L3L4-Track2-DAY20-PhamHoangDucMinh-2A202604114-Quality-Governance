"""S13: xuất kết quả chất lượng thành metric Prometheus (Track 5 / Module 6: Prometheus + Grafana).

Job batch không sống đủ lâu để Prometheus scrape, nên mẫu chuẩn là đẩy lên Pushgateway
rồi Prometheus scrape Pushgateway với honor_labels: true. Bài này viết định dạng text exposition
bằng tay để hiểu nó; khi làm thật có thể dùng prometheus-client (CollectorRegistry + push_to_gateway).
"""
from datetime import datetime
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ACTION_LEVEL = {"PASS": 0, "WARN": 1, "QUARANTINE": 2, "HOLD": 3}


def render_metrics(rules: list, batch_action: str, finished_at: str) -> str:
    """Nhận kết quả luật [{"rule_id", "dimension", "pass_rate" (0–100 hoặc None), "eligible_count"}],
    hành động của batch (PASS/WARN/QUARANTINE/HOLD) và mốc kết thúc UTC "...Z".
    Trả văn bản text exposition 0.0.4, mỗi họ metric có dòng # HELP và # TYPE gauge:
    - n20_quality_rule_pass_ratio{dimension,rule_id}: pass_rate / 100, làm tròn 4 chữ số.
      Luật có pass_rate None (không có hàng đủ điều kiện) thì bỏ qua, không phát NaN.
    - n20_quality_rule_eligible_rows{dimension,rule_id}: eligible_count (mọi luật).
    - n20_quality_batch_action_level: theo ACTION_LEVEL.
    - n20_quality_last_success_timestamp_seconds: epoch giây của finished_at, chỉ khi batch PASS hoặc WARN.
    Nhãn sắp theo tên; giá trị nhãn thoát \\ thành \\\\, " thành \\" và xuống dòng thành \\n.
    Mẫu trong cùng họ sắp theo rule_id. Văn bản kết thúc bằng một ký tự xuống dòng.
    """
    if batch_action not in ACTION_LEVEL:
        raise ValueError(f"Hành động batch lạ: {batch_action}")
    ordered = sorted(rules, key=lambda rule: rule["rule_id"])

    def labels(rule):
        pairs = sorted({"dimension": rule["dimension"], "rule_id": rule["rule_id"]}.items())
        return "{" + ",".join(f'{key}="{_escape(str(value))}"' for key, value in pairs) + "}"

    lines = []

    def family(name, help_text, samples):
        lines.extend([f"# HELP {name} {help_text}", f"# TYPE {name} gauge"])
        lines.extend(f"{name}{label} {value}" for label, value in samples)

    family("n20_quality_rule_pass_ratio", "Share of eligible units passing the quality rule (0-1).",
           [(labels(rule), repr(round(rule["pass_rate"] / 100, 4)))
            for rule in ordered if rule.get("pass_rate") is not None])
    family("n20_quality_rule_eligible_rows", "Eligible units evaluated by the quality rule.",
           [(labels(rule), str(int(rule["eligible_count"]))) for rule in ordered])
    family("n20_quality_batch_action_level", "Batch action level: 0 PASS, 1 WARN, 2 QUARANTINE, 3 HOLD.",
           [("", str(ACTION_LEVEL[batch_action]))])
    if batch_action in ("PASS", "WARN"):
        finished = datetime.fromisoformat(finished_at.replace("Z", "+00:00"))
        family("n20_quality_last_success_timestamp_seconds",
               "Unix time of the last PASS or WARN quality batch.",
               [("", str(int(finished.timestamp())))])
    return "\n".join(lines) + "\n"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def push_metrics(text: str, gateway_url: str, job: str = "n20_quality") -> int:
    """Tùy chọn, cần Pushgateway (compose profile obs). Gửi PUT {gateway_url}/metrics/job/{job}
    với Content-Type "text/plain; version=0.0.4". Trả mã HTTP. Chỉ chạy với địa chỉ 127.0.0.1.
    """
    parsed = urlparse(gateway_url)
    if parsed.scheme != "http" or parsed.hostname != "127.0.0.1":
        raise ValueError("Chỉ đẩy metric tới Pushgateway ở 127.0.0.1")
    request = Request(f"{gateway_url.rstrip('/')}/metrics/job/{job}", data=text.encode("utf-8"),
                      method="PUT", headers={"Content-Type": "text/plain; version=0.0.4"})
    with urlopen(request, timeout=10) as response:  # noqa: S310 - chỉ loopback
        return response.status
