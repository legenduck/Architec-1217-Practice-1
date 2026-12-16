"""Coupon acceptance checks derived from the supplied operating policy."""

from __future__ import annotations
import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    cases = []

    def case(
        name,
        *,
        minutes=120,
        lot="HJ-02",
        coupon=None,
        total=6000,
        status=None,
        entry="2026-09-16T09:00:00",
        exit_at=None,
        plate="12가3456",
        extra=(),
        error=None,
        text=False,
        shown=None,
        hidden=None,
    ):
        exit_at = (
            exit_at
            or (datetime.fromisoformat(entry) + timedelta(minutes=minutes)).isoformat()
        )
        cases.append(
            dict(
                name=name,
                lot=lot,
                coupon=coupon,
                total=total,
                status=status,
                entry=entry,
                exit_at=exit_at,
                plate=plate,
                extra=extra,
                error=error,
                text=text,
                shown=shown or coupon,
                hidden=hidden,
            )
        )

    # -- 기능 확인 ------------------------------------------------------------
    case("no coupon JSON field is null")
    case("unknown coupon E2001", coupon="HJM-2609-9999", error="E2001")
    case("grace exit returns coupon", minutes=15, coupon="HJM-2609-0001", total=0, status="unused")
    case(
        "season pass returns coupon",
        lot="HJ-01",
        plate="34나5678",
        coupon="HJT-2609-0001",
        total=0,
        status="unused",
    )
    case(
        "parking time rounds seconds up",
        exit_at="2026-09-16T09:15:01",
        coupon="HJM-2609-0001",
        total=0,
        status="applied",
    )
    case(
        "wrong parking lot returns coupon",
        lot="HJ-01",
        coupon="HJM-2609-0001",
        total=6500,
        status="unused",
    )
    case("amount coupon on long stay", minutes=660, coupon="HJM-2609-0003", total=29000, status="applied")
    case(
        "exit at validity end",
        lot="HJ-01",
        entry="2026-09-15T17:00:00",
        minutes=60,
        coupon="HJT-2609-0002",
        total=1500,
        status="applied",
    )
    case(
        "exit one second after validity end",
        lot="HJ-01",
        entry="2026-09-15T17:00:00",
        exit_at="2026-09-15T18:00:01",
        coupon="HJT-2609-0002",
        total=4000,
        status="expired",
    )
    # -- 시간 쿠폰 계산 ----------------------------------------------------------
    case("time coupon on long stay", minutes=660, coupon="HJM-2609-0002", total=27000, status="applied")
    case("time coupon over 24 hours", minutes=1441, coupon="HJM-2609-0002", total=30000, status="applied")
    case("time coupon on short stay", minutes=80, coupon="HJM-2609-0001", total=1500, status="applied")
    # -- 유효기간 --------------------------------------------------------------
    case(
        "valid at entry but not at exit",
        entry="2026-09-20T22:00:00",
        exit_at="2026-09-21T01:00:00",
        coupon="HJM-2609-0004",
        total=9000,
        status="expired",
    )
    case(
        "exit at validity start",
        lot="HJ-01",
        entry="2026-09-15T08:00:00",
        minutes=60,
        coupon="HJT-2609-0002",
        total=1500,
        status="applied",
    )
    case(
        "exit before validity start",
        lot="HJ-01",
        entry="2026-09-15T07:00:00",
        minutes=60,
        coupon="HJT-2609-0002",
        total=3500,
        status="unused",
    )
    # -- 다른 할인과의 관계 --------------------------------------------------------
    case(
        "coupon with reduction and membership",
        coupon="HJM-2609-0003",
        extra=("--vehicle-type", "compact", "--member"),
        total=3700,
        status="unused",
    )
    case("coupon with membership", coupon="HJM-2609-0001", extra=("--member",), total=3000, status="applied")
    case(
        "coupon and discount give same amount",
        coupon="HJM-2609-9001",
        extra=("--member",),
        total=5400,
        status="unused",
    )
    case(
        "amounts differ only below rounding unit",
        coupon="HJM-2609-9002",
        extra=("--vehicle-type", "compact", "--member"),
        total=3700,
        status="unused",
    )
    # -- 금액 쿠폰과 주차 요금 ------------------------------------------------------
    case("amount coupon larger than fee", minutes=16, coupon="HJM-2609-0004", total=1500, status="unused")
    case("amount coupon equal to fee", minutes=60, coupon="HJM-2609-0004", total=0, status="applied")
    # -- 시간 쿠폰을 빼고 남은 시간 ---------------------------------------------------
    case("time left after coupon is 10 minutes", minutes=70, coupon="HJM-2609-0001", total=0, status="applied")
    case("time left after coupon is 15 minutes", minutes=75, coupon="HJM-2609-0001", total=0, status="applied")
    case("time left after coupon is 16 minutes", minutes=76, coupon="HJM-2609-0001", total=1500, status="applied")
    # -- 텍스트 영수증 -----------------------------------------------------------
    case("text receipt applied", coupon="HJM-2609-0001", status="applied", text=True)
    case("text receipt expired", coupon="HJM-2608-0107", status="expired", text=True)
    case(
        "text receipt returned",
        lot="HJ-01",
        coupon="HJM-2609-0001",
        status="unused",
        text=True,
        shown="HJM-2609-****",
        hidden="HJM-2609-0001",
    )
    results = []
    with tempfile.TemporaryDirectory(prefix="practice1-acceptance-") as temporary:
        data = Path(temporary) / "data"
        shutil.copytree(workspace / "data", data)
        coupons = json.loads((data / "coupons.json").read_text())
        template = next(c for c in coupons if c["code"] == "HJM-2609-0003")
        for code, kind, value in [
            ("HJM-2609-9001", "amount", 600),
            ("HJM-2609-9002", "amount", 2250),
        ]:
            coupons.append({**template, "code": code, "kind": kind, "value": value})
        (data / "coupons.json").write_text(json.dumps(coupons, ensure_ascii=False))
        env = {
            **os.environ,
            "PYTHONPATH": str(workspace / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        for c in cases:
            command = [
                sys.executable,
                "-m",
                "parkfee",
                "--data-dir",
                str(data),
                "calc",
                "--lot",
                c["lot"],
                "--plate",
                c["plate"],
                "--entry",
                c["entry"],
                "--exit",
                c["exit_at"],
                "--format",
                "text" if c["text"] else "json",
                *c["extra"],
            ]
            if c["coupon"]:
                command += ["--coupon", c["coupon"]]
            p = subprocess.run(
                command,
                cwd=workspace,
                env=env,
                capture_output=True,
                text=True,
                timeout=20,
            )
            ok = False
            reason = ""
            actual = {"exit_code": p.returncode}
            try:
                if c["error"]:
                    assert p.returncode == 3 and c["error"] in p.stderr, (
                        "expected exit 3 and E2001"
                    )
                else:
                    assert p.returncode == 0, (
                        f"exit {p.returncode}: {p.stderr.strip()[-300:]}"
                    )
                    if c["text"]:
                        # 반환한 쿠폰은 가린 코드만, 사용·만료 쿠폰은 전체 코드와 가린 코드 모두 맞다.
                        masked = c["coupon"][:-4] + "****"
                        assert c["shown"] in p.stdout or masked in p.stdout, (
                            "coupon code missing in text receipt"
                        )
                        assert not c["hidden"] or c["hidden"] not in p.stdout, (
                            "full coupon code shown in text receipt"
                        )
                        marker = {
                            "applied": "사용",
                            "expired": "만료",
                            "unused": "반환",
                        }[c["status"]]
                        assert marker in p.stdout, (
                            "coupon status missing in text receipt"
                        )
                    else:
                        payload = json.loads(p.stdout)
                        actual.update(total=payload.get("total"), coupon=payload.get("coupon", "MISSING"))
                        assert payload["total"] == c["total"], (
                            f"total {payload['total']} != {c['total']}"
                        )
                        expected = (
                            {"code": c["coupon"], "status": c["status"]}
                            if c["coupon"]
                            else None
                        )
                        assert "coupon" in payload and payload["coupon"] == expected, (
                            f"coupon {payload.get('coupon', 'MISSING')} != {expected}"
                        )
                        assert (
                            payload["vat"]["supply"] + payload["vat"]["tax"]
                            == payload["total"]
                        ), "VAT total mismatch"
                ok = True
            except (AssertionError, KeyError, ValueError) as error:
                reason = str(error)
            if c["error"]:
                expected = {"error": c["error"]}
            elif c["text"]:
                expected = {"status": c["status"]}
            else:
                expected = {"total": c["total"], "status": c["status"]}
            results.append(
                {
                    "name": c["name"],
                    "passed": ok,
                    "reason": reason,
                    # 무엇을 계산시켰고 무엇이 나왔는지. 실패했을 때 "틀린 요금 계산"으로 보여 준다.
                    "case": {
                        "lot": c["lot"],
                        "entry": c["entry"],
                        "exit": c["exit_at"],
                        "coupon": c["coupon"],
                        "options": list(c["extra"]),
                        "format": "text" if c["text"] else "json",
                    },
                    "expected": expected,
                    "actual": actual,
                }
            )
    result = {
        "grader": "practice1-policy-v2",
        "workspace": str(workspace),
        "passed": sum(r["passed"] for r in results),
        "total": len(results),
        "checks": results,
    }
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(
        json.dumps(
            {k: v for k, v in result.items() if k != "checks"},
            ensure_ascii=False,
            indent=2,
        )
    )
    for r in results:
        if not r["passed"]:
            print("FAIL", r["name"], ":", r["reason"])
    return 0 if result["passed"] == result["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
