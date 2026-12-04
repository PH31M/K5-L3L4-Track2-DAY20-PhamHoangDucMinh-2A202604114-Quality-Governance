# Báo cáo công bố orders

Trả lời năm câu R7 bằng kết quả của chính lần chạy đã nộp. Mỗi câu 3–6 câu văn, toàn báo cáo tối đa 2 trang. Nêu số đo hoặc ID, đường dẫn và cơ chế tạo kết quả.

Giữ các tiêu đề và viết câu trả lời ngay dưới dòng nguồn số liệu.

## R1 · Chất lượng và đối soát

Trên dữ liệu tích hợp, từng chiều có bao nhiêu đơn vị lỗi và action nào được áp dụng? Rule nào dùng `WARN` thay cho `HOLD`, và điều gì xảy ra nếu đổi mức? Vì sao Gold so theo nhóm? Dẫn chênh lệch O-1042.

Nguồn số liệu: `results/quality.json` (khóa `integration`), `results/integration.json`, `results/gate.json` (`hold.order_diffs`).

Trên lô tích hợp, `results/quality.json` ghi Q01 accuracy 32/4.054 khóa `order_id/source_seq` lỗi (HOLD), Q02 consistency 8/2.000 đơn tại cutoff (HOLD), Q03 completeness 9/4.252 lần nhận (QUARANTINE), Q04 validity 27/4.252 (QUARANTINE), Q05 uniqueness 162/4.090 khóa lặp (WARN) và Q06 timeliness 60/4.252 nhận trễ, tỷ lệ 98,6 % ≥ 95 nên PASS. `decide_action` lấy mức nặng nhất nên `intake_action = HOLD`. Sau khi cách ly 107 lần nhận (`quarantine_by_rule`: Bronze 10, xung đột Silver 24, Q01 20, Q02 17, Q03 9, Q04 27) và gộp 150 replay, `silver_decision = PUBLISH` với 1.630 hàng, 42 nhóm, 358.429.000 VND (`results/integration.json`). Q05 và Q06 dùng `WARN`: khóa lặp là hệ quả bình thường của at-least-once và đã được `deduplicate` giữ đúng một hàng. Nếu nâng Q05 lên HOLD, mọi lô có replay sẽ bị chặn dù tiền không sai. Ngược lại, hạ Q01 xuống WARN thì số tiền lệch ledger sẽ vào Gold. Gold so theo grain `(cutoff_utc, order_date_utc, region, currency)` vì tổng lô có thể che một khoản dịch giữa hai nhóm. Ở ca hold, nhóm NORTH 2026-12-03 có Silver 2 hàng/460.000 VND, còn ứng viên có 3 hàng/700.000 VND. `order_diffs` chỉ ra O-1042 có 240.000 ở Silver và 480.000 ở ứng viên, tức replay bị đếm hai lần. Kết quả là `HOLD/GROUP_MISMATCH` và con trỏ giữ `gold-prev` (`results/gate.json`).

## R2 · Nguồn đối chứng

Chỉ ra một đơn cụ thể bị Q01 bắt nhưng qua Q04. Vì sao validity chưa đủ để bảo đảm accuracy và hệ thật cần nguồn đối chứng gì?

Nguồn số liệu: `results/quarantine.jsonl` (dòng `rule_id` = `Q01`), `data/integration/order_events.jsonl` (đọc dòng theo `raw_ref`), `data/integration/payments_ledger.csv`.

Lần nhận `orders:0:816` (`raw_ref` = `order_events.jsonl#L817`) bị cách ly với `rule_id = Q01`, `code = ACCURACY_MISMATCH`. Đó là đơn O-00141, `source_seq` 2, `status = paid`, `amount_vnd = 261500`. Q04 cho qua vì số tiền là số nguyên không âm và trạng thái thuộc miền hợp lệ. Tuy vậy, `payments_ledger.csv` ghi cùng khóa `(O-00141, 2)` là 261.000 VND, lệch 500 VND. Validity chỉ kiểm hình dạng và miền giá trị của chính bản ghi, nên một con số đúng kiểu nhưng sai vẫn lọt qua. Accuracy cần một nguồn độc lập nối theo khóa nghiệp vụ. Trong hệ thật đó là sổ thanh toán hoặc file đối soát settlement của cổng thanh toán/ngân hàng, kèm snapshot trạng thái của hệ OMS cho Q02.

## R3 · Hợp đồng và RACI

Giải thích ba kết quả bằng reason trong JUnit. Đề xuất version, thời gian giữ song song hai cột và người duyệt khi đổi `status` sang `order_status`. Ghi một dòng RACI từ ownership, có đúng một A. Nếu làm S2, đối chiếu với datacontract-cli.

Nguồn số liệu: `results/ci/results.xml`, `results/ci/summary.json`, `contracts/ownership.yaml`.

`results/ci/results.xml` có 3 testcase và 2 failure. `minor_rename` (1.4.0 → 1.5.0) nhận `BREAKING_REQUIRES_MAJOR` vì đổi tên tạo hai thay đổi BREAKING (`REMOVE status`, `ADD order_status` bắt buộc), nên fixture `SKIPPED`. `major_unapproved` lên 2.0.0 nhưng registry base `contracts/approvals.json` rỗng, nên nhận `MISSING_CONSUMER_APPROVAL`. `major_approved` có đủ ba phê duyệt gắn `to_version = 2.0.0` và SHA-256 `b48517a4…802b` của chính tệp candidate, migration khớp alias `status → order_status`, fixture đạt, nên nhận `PASS/MIGRATION_VERIFIED`. Tôi đề xuất làm theo expand–contract: phát hành 1.5.0 chỉ thêm `order_status` optional (minor) và ghi song song cả hai cột trong 30 ngày (bằng cửa sổ đối soát và quarantine), rồi phát hành 2.0.0 để bỏ `status` khi đủ phê duyệt của `revenue_dashboard`, `cancel_training_set` và `orders_agent`. Dòng RACI thay đổi hợp đồng là orders_owner **A**, orders_steward R, platform_custodian R, privacy_officer C, ba consumer C. S10 `validate_raci` xác nhận dòng này có đúng một A (`orders_owner`).

## R4 · Lineage và độ phủ

Nêu run ID thật của `normalize_orders` và đường tới `serving.orders_agent/order_status`. Coverage 2/3 cho phép kết luận gì về view và cần sự kiện nào để xác nhận?

Nguồn số liệu: `results/lineage/deck/events.jsonl`, `results/lineage/deck/impact.json`, `results/lineage/full/impact.json`.

Run `normalize_orders` có `runId = 7924f02e-8cad-5692-bb04-7b3993fccb16`, gồm START lúc 02:00:00Z và COMPLETE lúc 02:00:01Z. Cùng ID này nằm trong cột `_ol_run_id` của Silver (`results/gate.json`), nên mỗi hàng truy ngược được về run đã ghi nó. Đường tác động là `source.orders/status → bronze.order_events/after.status → silver.orders/status → serving.orders_agent/order_status`. Ca deck chỉ có 6 sự kiện của 3 job, thiếu run `ingest_orders`, nên cạnh `source.orders/status → bronze.order_events/after.status` không được quan sát và coverage là 2/3. Vì vậy, từ Bronze ta khẳng định được `CONFIRMED_IMPACT` lên view, còn từ nguồn chỉ là `POSSIBLE_IMPACT`: view có thể bị ảnh hưởng, nhưng chưa có bằng chứng. Để xác nhận cần cặp START/COMPLETE của `ingest_orders` mang `columnLineage` cho cạnh còn thiếu. Ca full có 8 sự kiện, đạt 3/3 và mọi mức đều `CONFIRMED_IMPACT`. Ở ca hold, `publish_gold` kết thúc bằng FAIL và không phát output.

## R5 · Quyền đọc và lưu giữ

Đối chiếu một allow và một deny theo request ID. Nêu một ca detector báo nhầm hoặc bỏ sót, hoặc ghi rõ kết quả quan sát nếu không có lỗi. Nhãn hợp đồng bảo vệ gì khi detector bỏ sót? Dựa trên Luật 91/2025/QH15 và Nghị định 356/2025/NĐ-CP, trường nào cần bảo vệ, view đáp ứng đến đâu và đề xuất giữ quarantine bao lâu? Dẫn điều khoản theo [LEGAL_NOTES](../docs/LEGAL_NOTES.md).

Nguồn số liệu: `results/audit.jsonl`, `results/access.json`, `results/pii.json` (`errors`), `docs/LEGAL_NOTES.md`.

`req-01` (agent_north, NORTH) nhận `ALLOW_REGION`. Request chạy đúng 1 câu SQL có tham số vùng lấy từ registry và trả 1 hàng O-1042 với `masked_email = n***@orders.invalid`, ghi chú `Gọi [PHONE] trước khi giao.` `req-03` (agent_north xin SOUTH) nhận `REGION_DENIED` với 0 lượt SQL và 0 hàng (`results/access.json`). Cả 8 request đều có một dòng audit mang mã lý do. Trên bộ công khai, detector đạt precision = recall = 1,0 (78 TP, `errors` rỗng trong `results/pii.json`), nên tôi không quan sát thấy lỗi span. Giới hạn là detector theo mẫu không nhận ra họ tên như `Khách mẫu 0`: nếu chỉ dựa vào `classify_columns`, `full_name` sẽ bị gắn `internal`. Nhãn `restricted` trong `contracts/customers.odcs.yaml` và projection 6 cột của view vẫn chặn cột này. Theo Nghị định 356 Điều 3 khoản 1, 7, 11, họ tên, điện thoại và số định danh là dữ liệu cá nhân cơ bản, còn email và `customer_id` liên kết được với một người. View đã thu hẹp cột, che email, thay span trong ghi chú và lọc theo vùng. Tuy vậy, email đã che cùng `order_id` vẫn có thể nối lại, nên view chưa phải dữ liệu khử nhận dạng theo Luật 91 Điều 2 khoản 11. Theo Luật 91 Điều 3 khoản 4 và Nghị định 356 Điều 9 khoản 2 điểm b–c, tôi đề xuất giữ quarantine 30 ngày cho đối soát và phát lại, rồi xóa. Ngoại lệ phải ghi lý do và người phê duyệt, còn hồ sơ sự cố lưu riêng tối thiểu 5 năm (Điều 29 khoản 1). Thời hạn cuối cùng cần pháp chế xác nhận.
