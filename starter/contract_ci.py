from typing import Literal

from lib.contracts import (contract_columns, contract_primary_key, enum, fixture_valid, logical_type,
                           migration_matches, valid_contract, version)
from lib.types import Approval, Change, CiResult, Contract, Migration, Ownership


def classify_changes(base: Contract, proposed: Contract) -> list[Change]:
    """Nhận hợp đồng ODCS base và candidate đã đọc.
    Trả danh sách Change có trường, dạng thay đổi và mức tương thích.
    Đổi tên được biểu diễn bằng hai thay đổi. Xét cả enum, khóa chính và mô tả.
    Đổi status thành order_status từ 1.4.0 lên 1.5.0 tạo 2 thay đổi phá tương thích.
    kind thuộc REMOVE, ADD, TYPE, REQUIRED, ENUM, DESCRIPTION, CLASSIFICATION, PRIMARY_KEY.
    classification là BREAKING hoặc COMPATIBLE theo docs/CONTRACT_RULES.md.
    Phần cột mất và cột thêm đã cấp sẵn. Cần bổ sung cột chung và khóa chính.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    old, new = contract_columns(base), contract_columns(proposed)
    changes = []
    for field in sorted(old.keys() - new.keys()):
        changes.append(Change(field, "REMOVE", "BREAKING", old[field]))
    for field in sorted(new.keys() - old.keys()):
        classification = "BREAKING" if new[field].get("required") else "COMPATIBLE"
        changes.append(Change(field, "ADD", classification, after=new[field]))
    for field in sorted(old.keys() & new.keys()):
        changes.extend(_column_changes(field, old[field], new[field]))
    old_key, new_key = contract_primary_key(base), contract_primary_key(proposed)
    if old_key != new_key:
        changes.append(Change(",".join(new_key), "PRIMARY_KEY", "BREAKING", old_key, new_key))
    return changes


def _column_changes(field: str, before: dict, after: dict) -> list[Change]:
    changes = []
    old_type, new_type = logical_type(before), logical_type(after)
    if old_type != new_type:
        widening = (old_type, new_type) == ("int", "bigint")
        changes.append(Change(field, "TYPE", "COMPATIBLE" if widening else "BREAKING",
                              old_type, new_type))
    old_required, new_required = bool(before.get("required")), bool(after.get("required"))
    if old_required != new_required:
        changes.append(Change(field, "REQUIRED", "BREAKING" if new_required else "COMPATIBLE",
                              old_required, new_required))
    old_enum, new_enum = enum(before), enum(after)
    if old_enum != new_enum:
        # Bỏ ràng buộc enum hoặc thêm giá trị là mở rộng miền; mọi trường hợp khác thu hẹp miền.
        widening = new_enum is None or (old_enum is not None and set(old_enum) <= set(new_enum))
        if old_enum is None or new_enum is None or set(old_enum) != set(new_enum):
            changes.append(Change(field, "ENUM", "COMPATIBLE" if widening else "BREAKING",
                                  old_enum, new_enum))
    if before.get("description") != after.get("description"):
        changes.append(Change(field, "DESCRIPTION", "COMPATIBLE",
                              before.get("description"), after.get("description")))
    if before.get("classification") != after.get("classification"):
        changes.append(Change(field, "CLASSIFICATION", "COMPATIBLE",
                              before.get("classification"), after.get("classification")))
    return changes


def required_bump(changes: list[Change]) -> Literal["major", "minor", "patch"]:
    """Nhận danh sách Change từ phép so hợp đồng.
    Trả major, minor hoặc patch tối thiểu theo thay đổi nghiêm trọng nhất.
    Danh sách rỗng có mức tối thiểu patch.
    Thêm 1 cột optional và sửa 1 mô tả yêu cầu minor, ví dụ 1.4.0 lên 1.5.0.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if any(change.classification == "BREAKING" for change in changes):
        return "major"
    if any(change.kind != "DESCRIPTION" for change in changes):
        return "minor"
    return "patch"


_BUMP_RANK = {"none": 0, "patch": 1, "minor": 2, "major": 3}


def _actual_bump(before: tuple[int, ...], after: tuple[int, ...]) -> str:
    if after[0] != before[0]:
        return "major" if after[0] > before[0] else "none"
    if after[1] != before[1]:
        return "minor" if after[1] > before[1] else "none"
    return "patch" if after[2] > before[2] else "none"


def contract_gate(base: Contract, proposed: Contract, migration: Migration | None,
                  trusted_approvals: list[Approval], ownership: Ownership,
                  rows: list[dict[str, object]]) -> CiResult:
    """Nhận base, candidate, migration tùy chọn, registry phê duyệt tin cậy, ownership và các hàng fixture.
    Trả CiResult(decision, reason, fixture_check, changes). decision là PASS hoặc BLOCK.
    reason theo bảng "Thứ tự quyết định" trong docs/CONTRACT_RULES.md. Hai reason khi PASS là
    COMPATIBLE_CHANGE (không tăng major) và MIGRATION_VERIFIED (tăng major).
    fixture_check là SKIPPED khi chưa chạy fixture, PASS hoặc FAIL khi đã chạy.
    version(contract) trả bộ số (major, minor, patch). migration_matches và fixture_valid
    được cấp sẵn trong lib/contracts.py.
    Kiểm hình dạng và phiên bản trước khi kiểm phê duyệt, migration và fixture. Fixture rỗng không xác nhận migration.
    Đổi cột ở 1.5.0 bị BLOCK. Candidate 2.0.0 cần đủ phê duyệt khớp digest và fixture đạt.

    Khi bị kẹt, xem docs/PSEUDOCODE.md và Ch4 s32–s44, Ch6 s59–s66 và s95.
    """
    if (not valid_contract(base) or not valid_contract(proposed)
            or base.document["id"] != proposed.document["id"]):
        return CiResult("BLOCK", "INVALID_CONTRACT")
    changes = classify_changes(base, proposed)
    needed = required_bump(changes)
    actual = _actual_bump(version(base), version(proposed))
    if needed == "major" and actual != "major":
        return CiResult("BLOCK", "BREAKING_REQUIRES_MAJOR", "SKIPPED", changes)
    if _BUMP_RANK[actual] < _BUMP_RANK[needed]:
        return CiResult("BLOCK", "VERSION_BUMP_TOO_SMALL", "SKIPPED", changes)
    major = actual == "major"
    if major:
        approved = {item.consumer_id for item in trusted_approvals
                    if item.to_version == proposed.document["version"]
                    and item.candidate_sha256 == proposed.sha256}
        if not ownership.required_consumers <= approved:
            return CiResult("BLOCK", "MISSING_CONSUMER_APPROVAL", "SKIPPED", changes)
        if not migration_matches(base, proposed, migration):
            return CiResult("BLOCK", "MIGRATION_MISMATCH", "SKIPPED", changes)
    if not fixture_valid(proposed, rows, migration if major else None):
        return CiResult("BLOCK", "FIXTURE_FAILED", "FAIL", changes)
    return CiResult("PASS", "MIGRATION_VERIFIED" if major else "COMPATIBLE_CHANGE", "PASS", changes)
